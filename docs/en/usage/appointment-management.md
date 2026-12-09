# Appointment Management (Appointment GUI)

The Appointment Manager is used to prepare for appointments with students. It links the appointments from your calendar with the information available in the system about the respective student.

## Starting the GUI

Run the classic Appointment GUI with:

```bash
python scripts/appointment_gui.py
```

Start the extended NiceGUI interface for email classes, search, and weekly appointments with:

```bash
python scripts/email_class_gui_nicegui.py
```

The **“Weekly Appointments & Profile”** tab in the NiceGUI interface uses the same domain logic, but adds participant switching, class-folder navigation, and an enlarged summary view.

## Features

*   **Weekly Overview:** Displays all appointments for the current week, read from `data/appointments.md`.  
*   **Student Context:** Selecting an appointment automatically searches for the matching student folder.  
    *   **How does it find the folder?**  
        The system first extracts the participant's name (or lastname) and email address from the appointment's participant information. Then, it searches for the folder based on the email class and the extracted lastname:  
        1. **Name Extraction:** The lastname is filtered from the participant string using regular expressions and text patterns (e.g., "Mustermann" from `max.mustermann@th-koeln.de` or "Mustermann" from `Mustermann Max <... >`).  
        2. **Class Path Mapping:** Each email class (e.g., *Bachelor Thesis*, *Project*) has a defined base path in the `classifier_paths.yaml` configuration. The system determines the class of the appointment (see below) and first checks the corresponding base path for a folder containing the student's lastname.  
        3. **Fallback Search:** If no folder is found in the specific class path (e.g., because the class of the appointment does not match or the folder is located elsewhere), the system searches all other configured base paths for a matching folder containing that lastname.  
    *   **How does the tool know the theme of the appointment / determine the email class?**  
        The decision is based on the appointment subject/title and the class paths configured in `classifier_paths.yaml`.

        **Previous logic:**  
        1. The system reads the configured email classes and their paths from `classifier_paths.yaml`.  
        2. It matches the appointment subject against the class names (case-insensitive). If the name of a class (for example `BachelorThesis`, `PraxisProjekt`, or `PAV_Prüfungsanmeldung`) appears in the subject, that class is assigned directly.  
        3. If no direct match is found, the GUI loads the existing `EmailClassifier` if a trained model is available and calls `predict_text()` with the appointment title. The predicted class is only used if it exists in `classifier_paths.yaml`. In the classic Appointment GUI, the predicted class folder is additionally checked for emails from the appointment participant; otherwise the system falls back to `"Other"`.  

        **Current NiceGUI logic:**  
        1. **Direct class-name match:** As before, an explicit class name in the appointment title has priority. This is fast, deterministic, and does not require a model.  
        2. **Trained email classifier:** If there is no direct match, the locally available `EmailClassifier` is used. The predicted class must exist in `classifier_paths.yaml`. If a participant folder is found for that class, NiceGUI additionally checks whether it contains `.msg` or `.eml` files matching the participant's email address or lastname. This prevents a semantically plausible title from pointing to the wrong class folder.  
        3. **Local Ollama fallback:** If neither the direct match nor the trained classifier yields a usable class, NiceGUI asks the locally configured Ollama model. The model receives only the appointment title and the list of allowed classes from `classifier_paths.yaml`, and it must return exactly one of those class names. The answer is accepted only if it matches a configured class.  
        4. **Fallback:** If the Ollama fallback also fails to provide a valid class, `"Other"` is used.  
*   **Summaries:** Displays the AI-generated conversation summary (`.emails_summary.md`) of the found main student directory.  
    *   **Does the GUI create the summary if it doesn't exist yet?**  
        Yes! If no summary exists yet for the found student folder or if the existing one is outdated (i.e., if the file date of `.emails_summary.md` is older than the newest email file `.msg` / `.eml` in the folder), the GUI automatically generates or updates the summary in the background. To do this, it reads the entire email history of the student and uses the local LLM to generate an up-to-date, structured summary, which is then saved as `.emails_summary.md` in the student's folder.  
    *   **NiceGUI extension:** In the **“Weekly Appointments & Profile”** tab, the summary box is significantly taller than before. Above the summary, the summarized folder path is shown as a link. The **“Open summarized folder”** button opens the corresponding folder directly in Windows Explorer.  
*   **Student Profiles (Steckbriefe):** Displays the student's current profile (interests, previous topics, preferred salutation, etc.).  
    *   **Is this also created by the GUI if it doesn't exist yet?**  
        Yes! When an appointment is selected and the participant's email address is known, the system calls the `PersonProfiler`. This checks whether a profile already exists under `D:\Steckbriefe\<email>.md` (or alternatively in the local folder `Steckbriefe/`). If no profile exists yet, the profiler searches for all emails from this person (up to 100 of the newest emails from all archive paths), incorporates information from the Knowledge Graph (e.g., roles, affiliations), determines the preferred salutation ("Du" or "Sie") through LLM analysis of recent direct emails, and automatically generates a new, detailed profile in Markdown. If a profile already exists, it is also automatically updated when new emails are found.  
    *   **Multiple participants:** If a calendar appointment contains several invited people, NiceGUI shows a **“Participant / conversation partner”** dropdown above the profile. Changing the selection reloads the profile, matched person folder, email lists, and `.emails_summary.md` for exactly that person.  
*   **Appointment-specific email lists:** In the **“Associated student folder & emails”** area, NiceGUI no longer shows a mixed file list. Instead, it provides two switchable tables for **Inbox** and **Sent**. Each table contains the 10 newest emails for the selected conversation partner in the email class determined from the appointment, sorted descending by date. The class used here is the same class selected via direct class-name match, trained classifier, or local Ollama fallback.  
*   **Class-folder context:** NiceGUI shows the class folder from `classifier_paths.yaml` for the detected email class. The **“Open class folder”** button opens it directly in Windows Explorer. An expandable **“Show top-level folder structure of the email class”** section lists the direct child folders of the class folder. Every folder is clickable. If a summary file (`_summary.md`, `.summary.md`, `.<folder>_summary.md` in the folder or its parent) exists for a child folder, the section **“Zusammenfassung”** is displayed without the heading; if that section is missing, **“Gesamtübersicht”** is used as a fallback.  
*   **File Explorer:** Allows direct access to all files in the student's folder (e.g., exposés, drafts).  

## Intelligent Appointment Booking & Conflict Checking

When the system responds to an email (Action 1: "Write reply"), it automatically checks the background for meeting proposals or meeting confirmations (acceptances) from the sender.

### How It Works

1. **Detection:** The LLM analyzes the incoming email for concrete meeting proposals (e.g., "Can we meet on Tuesday at 14:00?") or confirmations (e.g., "I accept the appointment on Monday at 15:30").  
2. **Intelligent Calendar Matching:**  
    - The system reads existing appointments from the file `data/appointments.md`.  
    - It intelligently checks whether an appointment or blocker already exists at the proposed or confirmed time:  
        - **Free:** If there is no appointment or only a blocker specifically designated for this appointment/student, the system is free. The appointment is booked directly in the calendar via the `manage_calendar_appointment` tool, and the person is invited. The system responds with the signal word `APPOINTMENT_BOOKED`.  
        - **Busy (Conflict):** If a completely different appointment or a generic blocker (e.g., another meeting, private event, etc.) is in the way, the system detects this as a conflict.  
3. **Alternative Suggestions on Conflict:**  
    - If a conflict is detected, the system automatically reads free appointment slots from `data/free_slots.md` (via the `get_appointment_slots` tool).  
    - It suggests these free times as alternatives in the reply email and asks the sender to make a new selection.  

### Action Unification (Action 1 & Action 3)

Since regular reply generation (Action 1: "Write reply") now performs this intelligent appointment and conflict check by default, a separate action for "Create calendar appointment and invite person" (formerly Action 3) has become redundant and has been removed from the system. Action 1 covers both cases seamlessly.

## Data Source

The appointments are usually exported via the Outlook VBA macro `AppointmentExport.bas`. The system reads this exported data and enriches it with knowledge from the local knowledge base.
