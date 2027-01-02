' =============================================================================
' AppointmentExport.bas
' Outlook VBA-Makro zum Exportieren von Terminen der kommenden 4 Wochen als Markdown
'
' Funktionsweise:
'   1. Greift auf die Kalender "Kalender (Nur dieser Computer)" UND "Kalender"
'      im Konto "daniel.gaida@th-koeln.de" zu.
'   2. Durchlaeuft die naechsten 4 Wochen (ab heute).
'   3. Extrahiert Datum, Uhrzeit, Dauer, Ort, Thema und Teilnehmer.
'   4. Schreibt alle Termine als Markdown-Tabelle in UTF-8 kodiert in:
'      D:\TH_Koeln\academic-memory-mcp\data\appointments.md
' =============================================================================

Option Explicit

' -----------------------------------------------------------------------------
' Konfiguration
' -----------------------------------------------------------------------------
Private Const ACCOUNT_NAME    As String = "daniel.gaida@th-koeln.de"
Private Const CALENDAR_NAME   As String = "Kalender (Nur dieser Computer)"
Private Const CALENDAR_NAME_2 As String = "Kalender"
Private Const OUTPUT_PATH    As String = "D:\TH_Koeln\academic-memory-mcp\data\appointments.md"
Private Const LOG_PATH       As String = "D:\TH_Koeln\academic-memory-mcp\data\logs\appointment-export.log"
Private Const LOOKAHEAD_DAYS As Long   = 28 ' 4 Wochen
Private Const MAX_DIAGNOSTIC_ITEMS As Long = 25000

' Private Status-Log-Schnittstelle zur Fehlerdiagnose
Private statusLog As String
Private exportErrorCount As Long
Private exportedAppointmentCount As Long
Private exportedAppointmentKeys As Object

' =============================================================================
' Hilfsprozeduren für Logging
' =============================================================================

''' Protokolliert eine Statusmeldung im privaten Log und im Debug-Fenster.
'''
''' Args:
'''     msg: Die zu protokollierende Meldung.
Private Sub LogStatus(ByVal msg As String)
    Debug.Print msg
    statusLog = statusLog & Format(Now, "HH:MM:SS") & " - " & msg & vbCrLf
End Sub

' =============================================================================
' Hauptprozedur
' =============================================================================

''' Einstiegspunkt fuer das Makro. Sucht beide Kalender und exportiert Termine.
Public Sub ExportAppointments()
    Dim ns          As Outlook.NameSpace
    Dim account     As Outlook.Account
    Dim store       As Outlook.Store
    Dim rootFolder  As Outlook.Folder
    Dim cal1        As Outlook.Folder
    Dim cal2        As Outlook.Folder
    Dim startDate   As Date
    Dim endDate     As Date
    Dim parentDir   As String
    Dim utf8Stream  As Object
    Dim idx         As Long

    On Error GoTo ExportError
    statusLog = ""
    exportErrorCount = 0
    exportedAppointmentCount = 0
    Set exportedAppointmentKeys = CreateObject("Scripting.Dictionary")
    LogStatus "Starte Terminexport..."
    LogStatus "Zielpfad: " & OUTPUT_PATH
    LogStatus "Logpfad: " & LOG_PATH

    Set ns = Application.GetNamespace("MAPI")

    ' Konto robust suchen via Loop über alle Accounts (prüft SMTP-Adresse und DisplayName)
    On Error Resume Next
    For idx = 1 To ns.Accounts.Count
        Set account = ns.Accounts.Item(idx)
        LogStatus "Prüfe Konto " & idx & ": SMTP='" & account.SmtpAddress & "', Name='" & account.DisplayName & "'"
        If LCase(account.SmtpAddress) = LCase(ACCOUNT_NAME) Or LCase(account.DisplayName) = LCase(ACCOUNT_NAME) Then
            LogStatus "Konto erfolgreich gefunden: " & account.SmtpAddress
            Exit For
        End If
        Set account = Nothing
    Next idx
    On Error GoTo 0

    ' Fallback auf Standard-Store, falls das Konto nicht explizit gefunden wurde
    If account Is Nothing Then
        LogStatus "HINWEIS: Konto '" & ACCOUNT_NAME & "' wurde nicht explizit in den Konten gefunden. Verwende Default-Store."
        On Error Resume Next
        Set store = ns.DefaultStore
        On Error GoTo 0
    Else
        Set store = account.DeliveryStore
    End If

    If store Is Nothing Then
        LogStatus "FEHLER: Store konnte nicht ermittelt werden."
        MsgBox "Store konnte nicht geladen werden." & vbCrLf & vbCrLf & "Status-Log:" & vbCrLf & statusLog, vbCritical, "Terminexport Fehler"
        GoTo ExportFinished
    End If

    LogStatus "Nutze Store: " & store.DisplayName
    Set rootFolder = store.GetRootFolder()

    ' Kalender-Ordner suchen
    On Error Resume Next
    Set cal1 = rootFolder.Folders(CALENDAR_NAME)
    If Not cal1 Is Nothing Then
        LogStatus "Kalender 1 '" & CALENDAR_NAME & "' in rootFolder gefunden."
    Else
        LogStatus "Kalender 1 '" & CALENDAR_NAME & "' nicht direkt in rootFolder gefunden."
    End If

    Set cal2 = rootFolder.Folders(CALENDAR_NAME_2)
    If Not cal2 Is Nothing Then
        LogStatus "Kalender 2 '" & CALENDAR_NAME_2 & "' in rootFolder gefunden."
    Else
        LogStatus "Kalender 2 '" & CALENDAR_NAME_2 & "' nicht direkt in rootFolder gefunden."
    End If
    On Error GoTo 0

    ' Fallback für Kalender 1: Standard-Kalender des Stores (olFolderCalendar = 9)
    If cal1 Is Nothing Then
        LogStatus "Suche Fallback-Kalender für Kalender 1 via store.GetDefaultFolder..."
        On Error Resume Next
        Set cal1 = store.GetDefaultFolder(olFolderCalendar)
        On Error GoTo 0
        If Not cal1 Is Nothing Then
            LogStatus "Fallback-Kalender 1 gefunden: " & cal1.Name & " (" & cal1.FolderPath & ")"
        Else
            LogStatus "FEHLER: store.GetDefaultFolder(olFolderCalendar) schlug fehl."
        End If
    End If

    If cal1 Is Nothing And cal2 Is Nothing Then
        LogStatus "FEHLER: Keiner der Kalender wurde gefunden."
        MsgBox "Keiner der Kalender wurde gefunden." & vbCrLf & vbCrLf & "Status-Log:" & vbCrLf & statusLog, vbCritical, "Terminexport Fehler"
        GoTo ExportFinished
    End If

    startDate = Date
    endDate = DateAdd("d", LOOKAHEAD_DAYS, startDate)

    ' Markdown Datei vorbereiten
    parentDir = Left(OUTPUT_PATH, InStrRev(OUTPUT_PATH, "\") - 1)
    If Not EnsureDirectory(parentDir) Then
        LogStatus "FEHLER: Zielverzeichnis konnte nicht erstellt werden: " & parentDir
        MsgBox "Zielverzeichnis konnte nicht erstellt werden: " & parentDir & vbCrLf & vbCrLf & "Status-Log:" & vbCrLf & statusLog, vbCritical, "Terminexport Fehler"
        GoTo ExportFinished
    End If

    ' ADODB.Stream fuer UTF-8 verwenden
    Set utf8Stream = CreateObject("ADODB.Stream")
    utf8Stream.Type = 2 ' adTypeText
    utf8Stream.Charset = "utf-8"
    utf8Stream.Open

    utf8Stream.WriteText "# Termine der kommenden 4 Wochen" & vbCrLf
    utf8Stream.WriteText vbCrLf
    utf8Stream.WriteText "Zeitraum: " & Format(startDate, "YYYY-MM-DD") & " bis " & Format(endDate, "YYYY-MM-DD") & vbCrLf
    utf8Stream.WriteText "Generiert am: " & Format(Now, "YYYY-MM-DD HH:MM:SS") & vbCrLf
    utf8Stream.WriteText vbCrLf
    utf8Stream.WriteText "| Datum | Uhrzeit | Dauer (Min) | Ort | Thema | Teilnehmer | EntryID | StoreID |" & vbCrLf
    utf8Stream.WriteText "| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |" & vbCrLf

    ' Termine aus beiden Kalendern verarbeiten
    If Not cal1 Is Nothing Then
        ProcessCalendar cal1, startDate, endDate, utf8Stream
    End If
    If Not cal2 Is Nothing Then
        If cal1 Is Nothing Then
            ProcessCalendar cal2, startDate, endDate, utf8Stream
        ElseIf cal2.EntryID <> cal1.EntryID Then
            ProcessCalendar cal2, startDate, endDate, utf8Stream
        Else
            LogStatus "Kalender 2 ist mit Kalender 1 identisch und wird nicht doppelt exportiert."
        End If
    End If

    utf8Stream.SaveToFile OUTPUT_PATH, 2 ' adSaveCreateOverWrite
    utf8Stream.Close

    If exportErrorCount > 0 Then
        LogStatus "Export mit " & exportErrorCount & " Fehler(n) beendet. Exportierte Termine: " & exportedAppointmentCount
        MsgBox "Der Terminexport wurde mit Fehlern beendet." & vbCrLf & _
               "Exportierte Termine: " & exportedAppointmentCount & vbCrLf & _
               "Fehler: " & exportErrorCount & vbCrLf & vbCrLf & _
               "Status-Log:" & vbCrLf & statusLog, vbCritical, "Terminexport Fehler"
    ElseIf exportedAppointmentCount = 0 Then
        LogStatus "WARNUNG: In den gefundenen Kalendern wurden keine Termine im Zeitraum exportiert."
        MsgBox "Es wurden keine Termine im Zeitraum gefunden." & vbCrLf & _
               "Bitte prüfen Sie im Status-Log den verwendeten Store, die Kalenderpfade und die Elementzahlen." & _
               vbCrLf & vbCrLf & "Status-Log:" & vbCrLf & statusLog, vbExclamation, "Terminexport ohne Ergebnisse"
    Else
        LogStatus "Export erfolgreich abgeschlossen in " & OUTPUT_PATH
        MsgBox exportedAppointmentCount & " Termine wurden exportiert nach:" & vbCrLf & OUTPUT_PATH & _
               vbCrLf & vbCrLf & "Status-Log:" & vbCrLf & statusLog, vbInformation, "Terminexport erfolgreich"
    End If
ExportFinished:
    SaveStatusLog
    Exit Sub

ExportError:
    exportErrorCount = exportErrorCount + 1
    LogStatus "FEHLER in ExportAppointments (" & Err.Number & "): " & Err.Description
    MsgBox "Der Terminexport wurde unerwartet abgebrochen." & vbCrLf & vbCrLf & _
           "Status-Log:" & vbCrLf & statusLog, vbCritical, "Terminexport Fehler"
    Resume ExportFinished
End Sub

''' Durchlaeuft einen Kalender-Ordner und schreibt gefilterte Termine in den Stream.
'''
''' Args:
'''     calFolder: Der zu verarbeitende Kalenderordner.
'''     startDate: Der Beginn des Zeitraums.
'''     endDate: Das Ende des Zeitraums.
'''     utf8Stream: Das ADODB.Stream Objekt zum Schreiben.
Private Sub ProcessCalendar(ByVal calFolder As Outlook.Folder, ByVal startDate As Date, ByVal endDate As Date, ByRef utf8Stream As Object)
    If calFolder Is Nothing Then
        LogStatus "ProcessCalendar übersprungen, da calFolder Nothing ist."
        Exit Sub
    End If

    LogStatus "Verarbeite Kalender: " & calFolder.Name & " (Pfad: " & calFolder.FolderPath & ")"

    Dim rawItems         As Outlook.Items
    Dim recurringItems   As Outlook.Items
    Dim totalCount      As Long
    Dim processedCount  As Long
    Dim exclusiveEnd    As Date

    On Error GoTo ErrHandler

    Set rawItems = calFolder.Items
    totalCount = rawItems.Count
    LogStatus "Anzahl Elemente in roher Kalender-Sammlung: " & totalCount
    exclusiveEnd = endDate
    LogStatus "Zeitraum lokal: " & Format(startDate, "YYYY-MM-DD HH:NN") & _
              " bis exklusiv " & Format(exclusiveEnd, "YYYY-MM-DD HH:NN")
    LogStatus "Es wird absichtlich KEIN Restrict-Filter verwendet."

    ' Weg 1: sortierte Serienansicht. Diese kann konkrete Vorkommen von Serien liefern.
    Set recurringItems = calFolder.Items
    recurringItems.Sort "[Start]"
    recurringItems.IncludeRecurrences = True
    LogStatus "WEG 1 startet: sortierte Sammlung mit IncludeRecurrences=True über GetFirst/GetNext."
    processedCount = ProcessItemsWithGetNext( _
        recurringItems, _
        startDate, _
        exclusiveEnd, _
        utf8Stream, _
        calFolder.Name, _
        "WEG 1" _
    )
    LogStatus "WEG 1 beendet. In diesem Weg zusätzlich exportiert: " & processedCount & _
              "; insgesamt eindeutige Termine: " & exportedAppointmentCount

    ' Weg 2: dieselbe Serienansicht per For Each. Outlooks Enumerator verhält sich
    ' je nach Store anders als GetFirst/GetNext und dient deshalb als Redundanz.
    LogStatus "WEG 2 startet: sortierte Sammlung mit IncludeRecurrences=True über For Each."
    processedCount = ProcessItemsWithForEach( _
        recurringItems, _
        startDate, _
        exclusiveEnd, _
        utf8Stream, _
        calFolder.Name, _
        "WEG 2", _
        True _
    )
    LogStatus "WEG 2 beendet. In diesem Weg zusätzlich exportiert: " & processedCount & _
              "; insgesamt eindeutige Termine: " & exportedAppointmentCount

    ' Weg 3: rohe Sammlung ohne Serienexpansion. Dieser Weg findet zumindest alle
    ' normalen Termine und Serien-Master, auch wenn Outlook die Expansion verweigert.
    rawItems.Sort "[Start]"
    rawItems.IncludeRecurrences = False
    LogStatus "WEG 3 startet: rohe sortierte Sammlung mit IncludeRecurrences=False über For Each."
    processedCount = ProcessItemsWithForEach( _
        rawItems, _
        startDate, _
        exclusiveEnd, _
        utf8Stream, _
        calFolder.Name, _
        "WEG 3", _
        False _
    )
    LogStatus "WEG 3 beendet. In diesem Weg zusätzlich exportiert: " & processedCount & _
              "; insgesamt eindeutige Termine: " & exportedAppointmentCount

    LogStatus "Kalender '" & calFolder.Name & "' vollständig untersucht. Gesamtzahl eindeutiger Exporte bisher: " & exportedAppointmentCount
    Exit Sub

ErrHandler:
    exportErrorCount = exportErrorCount + 1
    LogStatus "FEHLER in ProcessCalendar für '" & calFolder.Name & "' (" & Err.Number & "): " & Err.Description
    Exit Sub
End Sub

''' Formatiert ein AppointmentItem als Tabellenzeile.
'''
''' Args:
'''     appt: Das zu exportierende AppointmentItem.
'''     utf8Stream: Das Stream-Objekt zum Schreiben.
Private Sub WriteAppointmentToStream(ByVal appt As Outlook.AppointmentItem, ByRef utf8Stream As Object)
    Dim participants As String
    Dim entryId As String
    Dim storeId As String
    participants = GetRecipientEmails(appt)
    entryId = SafeAppointmentEntryId(appt)
    storeId = SafeAppointmentStoreId(appt)

    ' EntryID und StoreID erlauben der Arbeitszentrale eine eindeutige,
    ' ausdrücklich bestätigte Änderung genau dieses Outlook-Termins.
    utf8Stream.WriteText "| " & Format(appt.Start, "YYYY-MM-DD") & _
                         " | " & Format(appt.Start, "HH:MM") & _
                         " | " & appt.Duration & _
                         " | " & SanitizeMarkdown(appt.Location) & _
                         " | " & SanitizeMarkdown(appt.Subject) & _
                         " | " & participants & _
                         " | " & SanitizeMarkdown(entryId) & _
                         " | " & SanitizeMarkdown(storeId) & " |" & vbCrLf
End Sub

''' Durchläuft Outlook-Items sequenziell und protokolliert jedes gelieferte Element.
'''
''' Args:
'''     sourceItems: Ungefilterte, vorbereitete Outlook-Sammlung.
'''     startDate: Inklusive Untergrenze des Exportzeitraums.
'''     exclusiveEnd: Exklusive Obergrenze des Exportzeitraums.
'''     utf8Stream: Zieldatei für exportierte Termine.
'''     calendarName: Kalendername für Diagnosemeldungen.
'''     routeName: Name des redundanten Zugriffswegs.
'''
''' Returns:
'''     Anzahl neu exportierter, eindeutiger Termine dieses Zugriffswegs.
Private Function ProcessItemsWithGetNext( _
    ByVal sourceItems As Outlook.Items, _
    ByVal startDate As Date, _
    ByVal exclusiveEnd As Date, _
    ByRef utf8Stream As Object, _
    ByVal calendarName As String, _
    ByVal routeName As String _
) As Long
    Dim item As Object
    Dim itemIndex As Long
    Dim exportedCount As Long
    Dim skippedPastCount As Long
    Dim duplicateCountBefore As Long

    On Error GoTo RouteError
    duplicateCountBefore = exportedAppointmentKeys.Count
    Set item = sourceItems.GetFirst()
    If item Is Nothing Then LogStatus routeName & ": GetFirst lieferte Nothing."
    Do While Not item Is Nothing
        itemIndex = itemIndex + 1
        If IsAppointmentBeforeStart(item, startDate) Then
            skippedPastCount = skippedPastCount + 1
        Else
            If skippedPastCount > 0 Then
                LogStatus routeName & ": " & skippedPastCount & " vergangene Elemente vor " & _
                          Format(startDate, "YYYY-MM-DD HH:NN") & " ohne Einzelprotokoll übersprungen."
                skippedPastCount = 0
            End If
            LogCalendarItem item, calendarName, routeName, itemIndex
        End If
        If HandleCalendarItem(item, startDate, exclusiveEnd, utf8Stream, routeName) Then
            exportedCount = exportedCount + 1
        End If
        If ShouldStopAtEnd(item, exclusiveEnd) Then
            LogStatus routeName & ": Enddatum erreicht; Iteration wird nach Element " & itemIndex & " beendet."
            Exit Do
        End If
        If itemIndex >= MAX_DIAGNOSTIC_ITEMS Then
            LogStatus routeName & ": Sicherheitsgrenze von " & MAX_DIAGNOSTIC_ITEMS & " Elementen erreicht."
            Exit Do
        End If
        Set item = sourceItems.GetNext()
    Loop
    If skippedPastCount > 0 Then
        LogStatus routeName & ": " & skippedPastCount & " vergangene Elemente vor " & _
                  Format(startDate, "YYYY-MM-DD HH:NN") & " ohne Einzelprotokoll übersprungen."
    End If
    LogStatus routeName & ": Gelieferte Elemente insgesamt: " & itemIndex & _
              "; neu exportiert: " & exportedCount & _
              "; eindeutige Termine nach diesem Weg: " & exportedAppointmentKeys.Count & _
              "; vor diesem Weg bereits bekannt: " & duplicateCountBefore
    ProcessItemsWithGetNext = exportedCount
    Exit Function
RouteError:
    exportErrorCount = exportErrorCount + 1
    LogStatus "FEHLER in " & routeName & " für Kalender '" & calendarName & "' (" & Err.Number & "): " & Err.Description
    ProcessItemsWithGetNext = exportedCount
End Function

''' Durchläuft Outlook-Items per Enumerator und protokolliert jedes Element.
'''
''' Args:
'''     sourceItems: Ungefilterte, vorbereitete Outlook-Sammlung.
'''     startDate: Inklusive Untergrenze des Exportzeitraums.
'''     exclusiveEnd: Exklusive Obergrenze des Exportzeitraums.
'''     utf8Stream: Zieldatei für exportierte Termine.
'''     calendarName: Kalendername für Diagnosemeldungen.
'''     routeName: Name des redundanten Zugriffswegs.
'''     stopAtEnd: True, wenn die sortierte Serienansicht am Enddatum abbrechen darf.
'''
''' Returns:
'''     Anzahl neu exportierter, eindeutiger Termine dieses Zugriffswegs.
Private Function ProcessItemsWithForEach( _
    ByVal sourceItems As Outlook.Items, _
    ByVal startDate As Date, _
    ByVal exclusiveEnd As Date, _
    ByRef utf8Stream As Object, _
    ByVal calendarName As String, _
    ByVal routeName As String, _
    ByVal stopAtEnd As Boolean _
) As Long
    Dim item As Object
    Dim itemIndex As Long
    Dim exportedCount As Long
    Dim skippedPastCount As Long
    Dim duplicateCountBefore As Long

    On Error GoTo RouteError
    duplicateCountBefore = exportedAppointmentKeys.Count
    For Each item In sourceItems
        itemIndex = itemIndex + 1
        If IsAppointmentBeforeStart(item, startDate) Then
            skippedPastCount = skippedPastCount + 1
        Else
            If skippedPastCount > 0 Then
                LogStatus routeName & ": " & skippedPastCount & " vergangene Elemente vor " & _
                          Format(startDate, "YYYY-MM-DD HH:NN") & " ohne Einzelprotokoll übersprungen."
                skippedPastCount = 0
            End If
            LogCalendarItem item, calendarName, routeName, itemIndex
        End If
        If HandleCalendarItem(item, startDate, exclusiveEnd, utf8Stream, routeName) Then
            exportedCount = exportedCount + 1
        End If
        If stopAtEnd And ShouldStopAtEnd(item, exclusiveEnd) Then
            LogStatus routeName & ": Enddatum erreicht; Iteration wird nach Element " & itemIndex & " beendet."
            Exit For
        End If
        If itemIndex >= MAX_DIAGNOSTIC_ITEMS Then
            LogStatus routeName & ": Sicherheitsgrenze von " & MAX_DIAGNOSTIC_ITEMS & " Elementen erreicht."
            Exit For
        End If
    Next item
    If skippedPastCount > 0 Then
        LogStatus routeName & ": " & skippedPastCount & " vergangene Elemente vor " & _
                  Format(startDate, "YYYY-MM-DD HH:NN") & " ohne Einzelprotokoll übersprungen."
    End If
    LogStatus routeName & ": Gelieferte Elemente insgesamt: " & itemIndex & _
              "; neu exportiert: " & exportedCount & _
              "; eindeutige Termine nach diesem Weg: " & exportedAppointmentKeys.Count & _
              "; vor diesem Weg bereits bekannt: " & duplicateCountBefore
    ProcessItemsWithForEach = exportedCount
    Exit Function
RouteError:
    exportErrorCount = exportErrorCount + 1
    LogStatus "FEHLER in " & routeName & " für Kalender '" & calendarName & "' (" & Err.Number & "): " & Err.Description
    ProcessItemsWithForEach = exportedCount
End Function

''' Erkennt AppointmentItems vor dem Beginn des Exportzeitraums.
'''
''' Args:
'''     item: Von Outlook geliefertes Element.
'''     startDate: Inklusive Untergrenze des Exportzeitraums.
'''
''' Returns:
'''     True, wenn es sich um einen vergangenen Termin handelt.
Private Function IsAppointmentBeforeStart(ByVal item As Object, ByVal startDate As Date) As Boolean
    On Error GoTo ReadError
    If TypeOf item Is AppointmentItem Then IsAppointmentBeforeStart = (item.Start < startDate)
    Exit Function
ReadError:
    LogStatus "WARNUNG: Startzeit konnte für die Vergangenheitsprüfung nicht gelesen werden: " & Err.Description
End Function

''' Protokolliert alle diagnostisch relevanten Eigenschaften eines Outlook-Elements.
'''
''' Args:
'''     item: Von Outlook geliefertes Element.
'''     calendarName: Ursprünglicher Kalendername.
'''     routeName: Aktueller Zugriffsweg.
'''     itemIndex: Laufende Nummer dieses Zugriffswegs.
Private Sub LogCalendarItem(ByVal item As Object, ByVal calendarName As String, ByVal routeName As String, ByVal itemIndex As Long)
    On Error GoTo LogError
    If TypeOf item Is AppointmentItem Then
        LogStatus routeName & " | Kalender='" & calendarName & "' | Nr=" & itemIndex & _
                  " | Typ=AppointmentItem | Start=" & Format(item.Start, "YYYY-MM-DD HH:NN:SS") & _
                  " | Ende=" & Format(item.End, "YYYY-MM-DD HH:NN:SS") & _
                  " | Serie=" & CStr(item.IsRecurring) & _
                  " | Betreff='" & Replace(CStr(item.Subject), vbCrLf, " ") & "'"
    Else
        LogStatus routeName & " | Kalender='" & calendarName & "' | Nr=" & itemIndex & _
                  " | Typ=" & TypeName(item) & " | MessageClass='" & SafeMessageClass(item) & "'"
    End If
    Exit Sub
LogError:
    LogStatus routeName & " | Nr=" & itemIndex & " | FEHLER beim Protokollieren (" & Err.Number & "): " & Err.Description
End Sub

''' Exportiert ein Element genau einmal, wenn es im gewünschten Zeitraum liegt.
'''
''' Args:
'''     item: Zu prüfendes Outlook-Element.
'''     startDate: Inklusive Untergrenze.
'''     exclusiveEnd: Exklusive Obergrenze.
'''     utf8Stream: Zieldatei des Exports.
'''     routeName: Diagnosebezeichnung des Zugriffswegs.
'''
''' Returns:
'''     True, wenn ein neuer eindeutiger Termin geschrieben wurde.
Private Function HandleCalendarItem( _
    ByVal item As Object, _
    ByVal startDate As Date, _
    ByVal exclusiveEnd As Date, _
    ByRef utf8Stream As Object, _
    ByVal routeName As String _
) As Boolean
    Dim appointmentKey As String

    On Error GoTo HandleError
    If Not TypeOf item Is AppointmentItem Then Exit Function
    If item.Start < startDate Or item.Start >= exclusiveEnd Then Exit Function
    appointmentKey = BuildAppointmentExportKey(item)
    If exportedAppointmentKeys.Exists(appointmentKey) Then
        LogStatus routeName & ": Duplikat übersprungen: " & appointmentKey
        Exit Function
    End If
    WriteAppointmentToStream item, utf8Stream
    exportedAppointmentKeys.Add appointmentKey, True
    exportedAppointmentCount = exportedAppointmentCount + 1
    LogStatus routeName & ": EXPORTIERT: " & appointmentKey
    HandleCalendarItem = True
    Exit Function
HandleError:
    exportErrorCount = exportErrorCount + 1
    LogStatus "FEHLER beim Verarbeiten eines Elements in " & routeName & " (" & Err.Number & "): " & Err.Description
End Function

''' Prüft bei einer sortierten Sammlung, ob die obere Zeitgrenze erreicht ist.
'''
''' Args:
'''     item: Aktuelles Outlook-Element.
'''     exclusiveEnd: Exklusive Obergrenze.
'''
''' Returns:
'''     True bei einem AppointmentItem am oder nach dem Enddatum.
Private Function ShouldStopAtEnd(ByVal item As Object, ByVal exclusiveEnd As Date) As Boolean
    On Error GoTo ReadError
    If TypeOf item Is AppointmentItem Then ShouldStopAtEnd = (item.Start >= exclusiveEnd)
    Exit Function
ReadError:
    LogStatus "WARNUNG: Startzeit konnte für die Abbruchprüfung nicht gelesen werden: " & Err.Description
End Function

''' Erzeugt einen termininstanzspezifischen Schlüssel zur Duplikatunterdrückung.
'''
''' Args:
'''     appt: Outlook-Termin oder konkrete Serieninstanz.
'''
''' Returns:
'''     EntryID, Startzeit und Betreff als stabiler Exportschlüssel.
Private Function BuildAppointmentExportKey(ByVal appt As Outlook.AppointmentItem) As String
    BuildAppointmentExportKey = SafeAppointmentEntryId(appt) & "|" & _
                                Format(appt.Start, "YYYY-MM-DD HH:NN:SS") & "|" & _
                                CStr(appt.Subject)
End Function

''' Liest die MessageClass eines beliebigen Outlook-Elements fehlertolerant.
'''
''' Args:
'''     item: Outlook-Element unbekannten Typs.
'''
''' Returns:
'''     MessageClass oder leerer String.
Private Function SafeMessageClass(ByVal item As Object) As String
    On Error Resume Next
    SafeMessageClass = CStr(item.MessageClass)
    On Error GoTo 0
End Function

''' Liest die EntryID fehlertolerant, damit ein einzelner Termin den Export nicht abbricht.
'''
''' Args:
'''     appt: Das zu exportierende AppointmentItem.
'''
''' Returns:
'''     EntryID oder ein leerer String bei einem nicht gespeicherten Element.
Private Function SafeAppointmentEntryId(ByVal appt As Outlook.AppointmentItem) As String
    On Error GoTo ReadError
    SafeAppointmentEntryId = appt.EntryID
    Exit Function
ReadError:
    LogStatus "WARNUNG: EntryID für Termin '" & appt.Subject & "' konnte nicht gelesen werden: " & Err.Description
    SafeAppointmentEntryId = ""
End Function

''' Speichert das vollständige Status-Log dauerhaft als UTF-8-Datei.
'''
''' Returns:
'''     None. Schreibfehler werden in einem sichtbaren Warnfenster gemeldet.
Private Sub SaveStatusLog()
    Dim logDirectory As String
    Dim logStream As Object

    On Error GoTo SaveError
    logDirectory = Left(LOG_PATH, InStrRev(LOG_PATH, "\") - 1)
    If Not EnsureDirectory(logDirectory) Then
        Err.Raise vbObjectError + 2102, "SaveStatusLog", "Logverzeichnis konnte nicht erstellt werden: " & logDirectory
    End If

    Set logStream = CreateObject("ADODB.Stream")
    logStream.Type = 2 ' adTypeText
    logStream.Charset = "utf-8"
    logStream.Open
    logStream.WriteText "Terminexport vom " & Format(Now, "YYYY-MM-DD HH:MM:SS") & vbCrLf & _
                        "============================================================" & vbCrLf & _
                        statusLog
    logStream.SaveToFile LOG_PATH, 2 ' adSaveCreateOverWrite
    logStream.Close
    Exit Sub

SaveError:
    If Not logStream Is Nothing Then
        On Error Resume Next
        logStream.Close
        On Error GoTo 0
    End If
    MsgBox "Das Status-Log konnte nicht gespeichert werden:" & vbCrLf & LOG_PATH & _
           vbCrLf & vbCrLf & Err.Description, vbExclamation, "Terminexport Logfehler"
End Sub

''' Liest die StoreID des Terminordners fehlertolerant.
'''
''' Args:
'''     appt: Das zu exportierende AppointmentItem.
'''
''' Returns:
'''     StoreID oder ein leerer String, falls der Parent sie nicht bereitstellt.
Private Function SafeAppointmentStoreId(ByVal appt As Outlook.AppointmentItem) As String
    On Error GoTo ReadError
    SafeAppointmentStoreId = appt.Parent.StoreID
    Exit Function
ReadError:
    LogStatus "WARNUNG: StoreID für Termin '" & appt.Subject & "' konnte nicht gelesen werden: " & Err.Description
    SafeAppointmentStoreId = ""
End Function

''' Extrahiert alle Teilnehmer-E-Mail-Adressen.
'''
''' Args:
'''     appt: Das AppointmentItem.
'''
''' Returns:
'''     E-Mail-Adressen der Teilnehmer, durch Semikolon getrennt.
Private Function GetRecipientEmails(ByVal appt As Outlook.AppointmentItem) As String
    Dim recip As Outlook.Recipient
    Dim result As String
    Dim addr As String

    For Each recip In appt.Recipients
        addr = GetSmtpAddress(recip)
        If Len(addr) > 0 Then
            If Len(result) > 0 Then result = result & "; "
            result = result & addr
        End If
    Next recip

    GetRecipientEmails = result
End Function

''' Versucht die SMTP-Adresse eines Empfaengers zu ermitteln.
'''
''' Args:
'''     recip: Der Empfänger des Termins.
'''
''' Returns:
'''     Die SMTP-E-Mail-Adresse.
Private Function GetSmtpAddress(ByVal recip As Outlook.Recipient) As String
    On Error Resume Next
    Dim addrEntry As Outlook.AddressEntry
    Set addrEntry = recip.AddressEntry

    If addrEntry Is Nothing Then
        GetSmtpAddress = recip.Address
        Exit Function
    End If

    If addrEntry.AddressEntryUserType = olExchangeUserAddressEntry Or _
       addrEntry.AddressEntryUserType = olExchangeRemoteUserAddressEntry Then
        Dim exchUser As Outlook.ExchangeUser
        Set exchUser = addrEntry.GetExchangeUser()
        If Not exchUser Is Nothing Then
            GetSmtpAddress = exchUser.PrimarySmtpAddress
            Exit Function
        End If
    End If

    GetSmtpAddress = recip.Address
    On Error GoTo 0
End Function

''' Bereinigt Text fuer Markdown-Tabellen (entfernt Pipes und Zeilenumbrueche).
'''
''' Args:
'''     text: Der zu bereinigende Text.
'''
''' Returns:
'''     Der bereinigte Text.
Private Function SanitizeMarkdown(ByVal text As String) As String
    Dim result As String
    result = Replace(text, "|", "\|")
    result = Replace(result, vbCrLf, " ")
    result = Replace(result, vbCr, " ")
    result = Replace(result, vbLf, " ")
    SanitizeMarkdown = Trim(result)
End Function

''' Stellt sicher, dass ein Verzeichnis existiert.
'''
''' Args:
'''     path: Das Verzeichnis, das erstellt werden soll.
'''
''' Returns:
'''     True, wenn das Verzeichnis existiert oder erfolgreich erstellt wurde.
Private Function EnsureDirectory(ByVal path As String) As Boolean
    Dim fso As Object
    Set fso = CreateObject("Scripting.FileSystemObject")

    If fso.FolderExists(path) Then
        EnsureDirectory = True
        Exit Function
    End If

    Dim parentPath As String
    parentPath = fso.GetParentFolderName(path)

    If Len(parentPath) > 0 Then
        If Not EnsureDirectory(parentPath) Then
            EnsureDirectory = False
            Exit Function
        End If
    End If

    On Error Resume Next
    fso.CreateFolder path
    EnsureDirectory = (Err.Number = 0 Or fso.FolderExists(path))
    On Error GoTo 0
End Function
