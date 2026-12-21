"""Skript zum Trainieren des E-Mail-Klassifikators."""
from email_classifier.engine import (
    DEFAULT_OLLAMA_EMBEDDING_MODEL,
    EmailClassifier,
    EmailTransformerClassifier,
    OllamaEmbeddingClassifier,
    _is_ollama_embedding_model,
    resolve_model_path,
)
from mcp_university.utils.torch_utils import get_device
from pathlib import Path
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix
from sklearn.model_selection import GridSearchCV, train_test_split
from torch.utils.data import DataLoader, TensorDataset
import argparse
import logging
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns
import torch
import copy

# Logging konfigurieren
logging.basicConfig(level=logging.INFO, format='%(levelname)s: %(message)s')
logger = logging.getLogger(__name__)

LEARNING_RATE_SCHEDULERS = ("none", "step", "cosine", "plateau")


def create_learning_rate_scheduler(
    scheduler_name: str,
    optimizer: torch.optim.Optimizer,
    num_epochs: int,
) -> object | None:
    """Erstellt den ausgewählten Learning-Rate-Scheduler.

    Args:
        scheduler_name: Name des Schedulers: ``none``, ``step``, ``cosine``
            oder ``plateau``.
        optimizer: Optimizer, dessen Lernrate angepasst werden soll.
        num_epochs: Gesamtzahl der geplanten Trainingsepochen.

    Returns:
        Der konfigurierte PyTorch-Scheduler oder ``None``.

    Raises:
        ValueError: Wenn ein unbekannter Scheduler angegeben wurde.
    """
    if scheduler_name == "none":
        return None
    if scheduler_name == "step":
        return torch.optim.lr_scheduler.StepLR(
            optimizer,
            step_size=max(1, num_epochs // 3),
            gamma=0.1,
        )
    if scheduler_name == "cosine":
        return torch.optim.lr_scheduler.CosineAnnealingLR(
            optimizer,
            T_max=max(1, num_epochs),
        )
    if scheduler_name == "plateau":
        return torch.optim.lr_scheduler.ReduceLROnPlateau(
            optimizer,
            mode="min",
            factor=0.5,
            patience=1,
        )
    raise ValueError(f"Unbekannter Learning-Rate-Scheduler: {scheduler_name}")


def update_learning_rate_scheduler(
    scheduler: object | None,
    scheduler_name: str,
    validation_loss: float,
    optimizer: torch.optim.Optimizer,
) -> None:
    """Aktualisiert den Scheduler nach einer abgeschlossenen Epoche.

    Args:
        scheduler: Zu aktualisierender PyTorch-Scheduler oder ``None``.
        scheduler_name: Name des ausgewählten Schedulers.
        validation_loss: Mittlerer Validierungsverlust der Epoche.
        optimizer: Optimizer mit der aktuell gesetzten Lernrate.

    Returns:
        None.
    """
    if scheduler is None:
        return
    if scheduler_name == "plateau":
        scheduler.step(validation_loss)
    else:
        scheduler.step()
    current_learning_rate = optimizer.param_groups[0]["lr"]
    logger.info(
        f"Learning-Rate-Scheduler '{scheduler_name}': "
        f"Lernrate ist jetzt {current_learning_rate:.8g}."
    )


def update_early_stopping(
    validation_loss: float,
    best_validation_loss: float,
    epochs_without_improvement: int,
    model: torch.nn.Module,
    minimum_delta: float,
) -> tuple[float, int, dict | None]:
    """Aktualisiert den Zustand für Early Stopping.

    Args:
        validation_loss: Aktueller mittlerer Validierungsverlust.
        best_validation_loss: Bisher kleinster Validierungsverlust.
        epochs_without_improvement: Epochen seit der letzten Verbesserung.
        model: Trainiertes PyTorch-Modell.
        minimum_delta: Minimale Verringerung, die als Verbesserung gilt.

    Returns:
        Tuple aus bestem Verlust, neuem Zähler und optional kopierten Modellgewichten.
    """
    if validation_loss < best_validation_loss - minimum_delta:
        return validation_loss, 0, copy.deepcopy(model.state_dict())
    return best_validation_loss, epochs_without_improvement + 1, None


def get_default_embedding_cache_path(model_file: Path, embedding_model_name: str) -> Path:
    """Ermittelt den Standardpfad für den Ollama-Embedding-Cache.

    Args:
        model_file: Pfad zur Modelldatei des Klassifikators.
        embedding_model_name: Name des verwendeten Ollama-Embedding-Modells.

    Returns:
        Path: Modellabhängiger Cache-Pfad neben der Modelldatei.
    """
    safe_model_name = "".join(
        character if character.isalnum() else "_"
        for character in embedding_model_name
    ).strip("_")
    return model_file.with_name(f"{model_file.stem}_{safe_model_name}_embedding_cache.pkl")


def evaluate_and_save(
    classifier: EmailClassifier,
    texts: list,
    labels: list,
    output_dir: Path,
    prefix: str = "train",
    cv_results: dict = None,
    embeddings: np.ndarray = None,
) -> None:
    """Evaluiert das Modell und speichert Metriken und Konfusionsmatrix.

    Args:
        classifier: Der trainierte Klassifikator.
        texts: Liste der Texte.
        labels: Liste der wahren Labels.
        output_dir: Verzeichnis zum Speichern der Ergebnisse.
        prefix: Präfix für die Dateinamen.
        cv_results: Ergebnisse der Kreuzvalidierung (optional).
        embeddings: Bereits vorberechnete Ollama-Embeddings für die Texte.
    """
    output_dir.mkdir(parents=True, exist_ok=True)

    # Vorhersagen
    if classifier.method == "transformer":
        classifier.classifier.eval()
        y_pred_idx = []
        device = get_device()
        classifier.classifier.to(device)
        with torch.no_grad():
            if isinstance(classifier.classifier, OllamaEmbeddingClassifier) or classifier.uses_ollama_embeddings:
                if embeddings is None:
                    logger.info(f"Erzeuge Ollama-Embeddings für {len(texts)} Texte zur Evaluierung...")
                    embeddings = classifier.get_ollama_embeddings(texts)
                else:
                    logger.info(f"Nutze {len(embeddings)} vorberechnete Ollama-Embeddings zur Evaluierung.")
                dataset = TensorDataset(torch.tensor(embeddings, dtype=torch.float32))
                loader = DataLoader(dataset, batch_size=32)
                num_batches = len(loader)
                logger.info(f"Starte Batch-Vorhersage ({num_batches} Batches)...")
                for i, (batch_embeddings,) in enumerate(loader):
                    outputs = classifier.classifier(batch_embeddings.to(device))
                    preds = torch.argmax(outputs, dim=1)
                    y_pred_idx.extend(preds.cpu().numpy())
                    if (i + 1) % 10 == 0 or (i + 1) == num_batches:
                        logger.info(f"Evaluierung: Batch {i + 1}/{num_batches} verarbeitet.")
            else:
                # Batchweise Verarbeitung für Evaluierung
                logger.info(f"Tokenisiere {len(texts)} Texte für die Evaluierung...")
                encodings = classifier.tokenizer(texts, truncation=True, padding=True, max_length=512, return_tensors="pt")
                dataset = TensorDataset(encodings["input_ids"], encodings["attention_mask"])
                loader = DataLoader(dataset, batch_size=8)
                num_batches = len(loader)
                logger.info(f"Starte Batch-Vorhersage ({num_batches} Batches)...")
                for i, batch in enumerate(loader):
                    ids, mask = [t.to(device) for t in batch]
                    outputs = classifier.classifier(ids, mask)
                    preds = torch.argmax(outputs, dim=1)
                    y_pred_idx.extend(preds.cpu().numpy())
                    if (i + 1) % 10 == 0 or (i + 1) == num_batches:
                        logger.info(f"Evaluierung: Batch {i + 1}/{num_batches} verarbeitet.")
        y_pred_idx = np.array(y_pred_idx)
    else:
        X = classifier.get_features(texts, train=False)
        y_pred_idx = classifier.classifier.predict(X)

    y_pred = [str(val) for val in classifier.label_encoder.inverse_transform(y_pred_idx.astype(int))]

    # Metriken berechnen
    accuracy = accuracy_score(labels, y_pred)
    report = classification_report(labels, y_pred)
    cm = confusion_matrix(labels, y_pred, labels=classifier.label_encoder.classes_)

    # 1. Konfusionsmatrix plotten
    plt.figure(figsize=(10, 8))
    sns.heatmap(cm, annot=True, fmt='d', cmap='Blues',
                xticklabels=classifier.label_encoder.classes_,
                yticklabels=classifier.label_encoder.classes_)
    plt.title(f'Konfusionsmatrix ({prefix.capitalize()})')
    plt.ylabel('Wahre Klasse')
    plt.xlabel('Vorhergesagte Klasse')
    plt.tight_layout()

    img_path = output_dir / f"{prefix}_confusion_matrix.png"
    plt.savefig(img_path, dpi=300)
    plt.close()
    logger.info(f"Konfusionsmatrix gespeichert unter {img_path}")

    # 2. Metriken in MD-Datei speichern
    md_path = output_dir / f"{prefix}_metrics.md"
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(f"# Evaluierungsergebnisse ({prefix})\n\n")

        if cv_results:
            f.write("## Kreuzvalidierung (Cross-Validation)\n\n")
            f.write(f"**Beste Parameter:** `{cv_results['best_params']}`\n\n")
            f.write(f"**Bester CV-Score (Accuracy):** {cv_results['best_score']:.2%}\n\n")
            f.write("### Alle Experimente\n\n")
            cv_df = pd.DataFrame(cv_results['results'])
            # Nur relevante Spalten anzeigen
            cols = [col for col in cv_df.columns if col.startswith('param_') or col in ['mean_test_score', 'std_test_score', 'rank_test_score']]
            f.write(cv_df[cols].sort_values('rank_test_score').to_markdown(index=False))
            f.write("\n\n")

        if prefix == "train":
            f.write(f"**Genauigkeit auf Trainingsdaten (Accuracy):** {accuracy:.2%}\n\n")
        else:
            f.write(f"**Genauigkeit auf Validierungsdaten (Accuracy):** {accuracy:.2%}\n\n")
        f.write("## Klassifizierungsbericht\n\n")
        f.write("```\n")
        f.write(report)
        f.write("\n```\n\n")
        f.write("## Konfusionsmatrix\n\n")
        cm_df = pd.DataFrame(cm, index=classifier.label_encoder.classes_, columns=classifier.label_encoder.classes_)
        f.write(cm_df.to_markdown())
        f.write("\n")

    logger.info(f"Metriken gespeichert unter {md_path}")

def main() -> None:
    """Main function for training the classifier."""
    from mcp_university.config import get_config
    get_config() # Sicherstellen, dass .env geladen ist
    parser = argparse.ArgumentParser(description="Trainiert einen E-Mail-Klassifikator.")
    parser.add_argument("data_dir", type=str, help="Pfad zum Verzeichnis mit den Trainingsdaten (Unterordner pro Klasse).")
    parser.add_argument("--model-path", type=str, default="data/email_classifier.pkl", help="Pfad zum Speichern des Modells.")
    parser.add_argument("--mode", type=str, choices=["tfidf", "embedding", "combined"], default="tfidf",
                        help="Modus der Merkmalsextraktion (default: tfidf).")
    parser.add_argument("--method", type=str, choices=["randomforest", "xgboost", "transformer"], default="transformer",
                        help="Klassifizierungsmethode (default: transformer).")
    parser.add_argument(
        "--embedding-model",
        type=str,
        default=DEFAULT_OLLAMA_EMBEDDING_MODEL,
        help=f"Embedding- oder Transformer-Modell (default: {DEFAULT_OLLAMA_EMBEDDING_MODEL} via Ollama)."
    )
    parser.add_argument(
        "--embedding-cache-path",
        type=str,
        default=None,
        help="Optionaler Pfad zum persistenten Ollama-Embedding-Cache."
    )
    parser.add_argument(
        "--disable-embedding-cache",
        action="store_true",
        help="Deaktiviert den persistenten Ollama-Embedding-Cache für diesen Trainingslauf."
    )
    parser.add_argument(
        "--epochs",
        type=int,
        default=None,
        help="Anzahl der Epochen (Standard: 20 für Ollama-Embeddings, sonst 3).",
    )
    parser.add_argument(
        "--learning-rate",
        type=float,
        default=None,
        help="Lernrate (Standard: 1e-3 für Ollama-Embeddings, sonst 2e-5).",
    )
    parser.add_argument(
        "--lr-scheduler",
        choices=LEARNING_RATE_SCHEDULERS,
        default="none",
        help=(
            "Learning-Rate-Scheduler für Transformer-Training: none, step, "
            "cosine oder plateau (Standard: none)."
        ),
    )
    parser.add_argument(
        "--dropout-rate",
        type=float,
        default=None,
        help="Dropout-Rate zwischen 0 und kleiner 1 (Standard: 0.3 bzw. 0.1).",
    )
    parser.add_argument(
        "--early-stopping",
        action="store_true",
        help="Beendet das Training, wenn sich der Validierungsverlust nicht mehr verbessert.",
    )
    parser.add_argument(
        "--early-stopping-patience",
        type=int,
        default=3,
        help="Epochen ohne Verbesserung vor dem Early Stopping (Standard: 3).",
    )
    parser.add_argument(
        "--early-stopping-min-delta",
        type=float,
        default=0.0,
        help="Minimale Verbesserung des Validierungsverlusts (Standard: 0.0).",
    )

    args = parser.parse_args()

    epochs = getattr(args, "epochs", None)
    learning_rate_argument = getattr(args, "learning_rate", None)
    learning_rate_scheduler_name = getattr(args, "lr_scheduler", "none")
    dropout_rate = getattr(args, "dropout_rate", None)
    early_stopping = getattr(args, "early_stopping", False)
    early_stopping_patience = getattr(args, "early_stopping_patience", 3)
    early_stopping_min_delta = getattr(args, "early_stopping_min_delta", 0.0)
    if not isinstance(epochs, (int, type(None))):
        epochs = None
    if not isinstance(learning_rate_argument, (int, float, type(None))):
        learning_rate_argument = None
    if learning_rate_scheduler_name not in LEARNING_RATE_SCHEDULERS:
        learning_rate_scheduler_name = "none"
    if not isinstance(dropout_rate, (int, float, type(None))):
        dropout_rate = None
    if not isinstance(early_stopping, bool):
        early_stopping = False
    if not isinstance(early_stopping_patience, int):
        early_stopping_patience = 3
    if not isinstance(early_stopping_min_delta, (int, float)):
        early_stopping_min_delta = 0.0

    if epochs is not None and epochs < 1:
        parser.error("--epochs muss mindestens 1 sein.")
    if learning_rate_argument is not None and learning_rate_argument <= 0:
        parser.error("--learning-rate muss größer als 0 sein.")
    if dropout_rate is not None and not 0 <= dropout_rate < 1:
        parser.error("--dropout-rate muss zwischen 0 (inklusive) und 1 (exklusive) liegen.")
    if early_stopping_patience < 1:
        parser.error("--early-stopping-patience muss mindestens 1 sein.")

    data_path = Path(args.data_dir)
    if not data_path.exists():
        logger.error(f"Datenverzeichnis {args.data_dir} existiert nicht.")
        return

    logger.info(f"Starte Training im Modus '{args.mode}' mit Methode '{args.method}'...")
    classifier = EmailClassifier(mode=args.mode, method=args.method, embedding_model_name=args.embedding_model)

    # Bestehendes Modell laden falls vorhanden
    model_file = resolve_model_path(args.model_path, args.method, args.mode)
    if model_file.exists():
        logger.info(f"Bestehendes Modell gefunden unter {model_file}. Lade für mögliches Weiter-Training...")
        try:
            classifier.load(model_file)
        except Exception as e:
            logger.warning(f"Bestehendes Modell konnte nicht geladen werden: {e}")

    try:
        # Überprüfen, ob das geladene Modell mit dem angegebenen Embedding-Modell kompatibel ist
        if classifier.is_trained:
            if classifier.embedding_model_name != args.embedding_model:
                logger.info(
                    f"Embedding-Modell hat sich geändert von '{classifier.embedding_model_name}' "
                    f"zu '{args.embedding_model}'. Trainiere neues Modell."
                )
                classifier.is_trained = False
                classifier.embedding_model_name = args.embedding_model
                if args.method == "transformer":
                    classifier.classifier = None
                    if _is_ollama_embedding_model(args.embedding_model):
                        classifier.tokenizer = None
                    else:
                        from transformers import AutoTokenizer
                        import os
                        classifier.tokenizer = AutoTokenizer.from_pretrained(
                            args.embedding_model,
                            token=os.environ.get("HF_TOKEN")
                        )

        # Daten laden
        texts, labels = classifier.preprocess_data(data_path)
        if not texts:
            logger.error(f"Keine Trainingsdaten in {args.data_dir} gefunden.")
            return

        # 1. Daten in Train und Validation splitte (90/10)
        # Wir splitten die Rohtexte und Labels, bevor wir sie encoden/tokenisieren
        texts_train, texts_val, labels_train, labels_val = train_test_split(
            texts, labels, test_size=0.1, random_state=42, stratify=labels
        )
        logger.info(f"Daten aufgeteilt: {len(texts_train)} Training, {len(texts_val)} Validation.")

        # Labels encoden (auf Basis der vollständigen Daten fitten)
        # Wenn Modell geladen wurde, prüfen wir ob die Klassen kompatibel sind
        if classifier.is_trained:
            try:
                # Versuche neue Labels mit altem Encoder zu transformieren
                classifier.label_encoder.transform(labels)
                num_classes = len(classifier.label_encoder.classes_)
                logger.info(f"Klassen sind kompatibel mit dem geladenen Modell ({num_classes} Klassen).")
            except ValueError:
                logger.info("Neue Klassen gefunden oder Reihenfolge anders. LabelEncoder wird neu gefittet.")
                classifier.label_encoder.fit(labels)
                num_classes = len(classifier.label_encoder.classes_)
                # Falls sich die Anzahl der Klassen geändert hat, markieren wir das Modell als nicht trainiert für den Reset
                classifier.is_trained = False
        else:
            classifier.label_encoder.fit(labels)
            num_classes = len(classifier.label_encoder.classes_)

        y = classifier.label_encoder.transform(labels)
        y_train = classifier.label_encoder.transform(labels_train)
        y_val = classifier.label_encoder.transform(labels_val)

        if args.method == "transformer":
            device = get_device()
            if _is_ollama_embedding_model(args.embedding_model):
                logger.info(f"Starte Training mit Ollama-Embedding-Modell '{args.embedding_model}'...")
                if args.disable_embedding_cache:
                    logger.info("Ollama-Embedding-Cache ist für diesen Trainingslauf deaktiviert.")
                    train_embeddings = classifier.get_ollama_embeddings(texts_train)
                    val_embeddings = classifier.get_ollama_embeddings(texts_val)
                else:
                    embedding_cache_path = (
                        Path(args.embedding_cache_path)
                        if args.embedding_cache_path
                        else get_default_embedding_cache_path(model_file, args.embedding_model)
                    )
                    logger.info(f"Nutze Ollama-Embedding-Cache unter {embedding_cache_path}.")
                    train_embeddings = classifier.get_cached_ollama_embeddings(
                        texts_train,
                        cache_path=embedding_cache_path,
                    )
                    val_embeddings = classifier.get_cached_ollama_embeddings(
                        texts_val,
                        cache_path=embedding_cache_path,
                    )
                embedding_dim = int(train_embeddings.shape[1])

                if (
                    classifier.is_trained
                    and classifier.method == "transformer"
                    and isinstance(classifier.classifier, OllamaEmbeddingClassifier)
                    and classifier.classifier.embedding_dim == embedding_dim
                ):
                    logger.info("Setze Training des geladenen Ollama-Embedding-Klassifikators fort.")
                    classifier.classifier.to(device)
                else:
                    logger.info(
                        f"Initialisiere neuen OllamaEmbeddingClassifier (dim={embedding_dim}, classes={num_classes})."
                    )
                    classifier.classifier = OllamaEmbeddingClassifier(
                        embedding_dim=embedding_dim,
                        num_classes=num_classes,
                        dropout_rate=dropout_rate if dropout_rate is not None else 0.3,
                    ).to(device)
                    classifier.embedding_model_name = args.embedding_model
                    classifier.tokenizer = None

                dataset_train = TensorDataset(
                    torch.tensor(train_embeddings, dtype=torch.float32),
                    torch.tensor(y_train, dtype=torch.long),
                )
                loader_train = DataLoader(dataset_train, batch_size=32, shuffle=True)

                dataset_val = TensorDataset(
                    torch.tensor(val_embeddings, dtype=torch.float32),
                    torch.tensor(y_val, dtype=torch.long),
                )
                loader_val = DataLoader(dataset_val, batch_size=32)

                num_epochs = epochs if epochs is not None else 20
                num_batches = len(loader_train)
                learning_rate = learning_rate_argument if learning_rate_argument is not None else 1e-3
                if dropout_rate is not None and classifier.is_trained:
                    classifier.classifier.dropout.p = dropout_rate
                optimizer = torch.optim.AdamW(classifier.classifier.parameters(), lr=learning_rate)
                learning_rate_scheduler = create_learning_rate_scheduler(
                    learning_rate_scheduler_name,
                    optimizer,
                    num_epochs,
                )
                criterion = torch.nn.CrossEntropyLoss()
                best_validation_loss = float("inf")
                epochs_without_improvement = 0
                best_model_state = None

                for epoch in range(num_epochs):
                    classifier.classifier.train()
                    total_train_loss = 0.0
                    for batch_embeddings, targets in loader_train:
                        optimizer.zero_grad()
                        outputs = classifier.classifier(batch_embeddings.to(device))
                        loss = criterion(outputs, targets.to(device))
                        loss.backward()
                        optimizer.step()
                        total_train_loss += loss.item()

                    classifier.classifier.eval()
                    total_val_loss = 0.0
                    with torch.no_grad():
                        for batch_embeddings, targets in loader_val:
                            outputs = classifier.classifier(batch_embeddings.to(device))
                            loss = criterion(outputs, targets.to(device))
                            total_val_loss += loss.item()

                    avg_train_loss = total_train_loss / num_batches
                    avg_val_loss = total_val_loss / len(loader_val)
                    update_learning_rate_scheduler(
                        learning_rate_scheduler,
                        learning_rate_scheduler_name,
                        avg_val_loss,
                        optimizer,
                    )
                    logger.info(
                        f"Epoche {epoch+1}/{num_epochs} abgeschlossen. "
                        f"Train Loss: {avg_train_loss:.4f}, Val Loss: {avg_val_loss:.4f}"
                    )
                    if early_stopping:
                        best_validation_loss, epochs_without_improvement, improved_state = update_early_stopping(
                            avg_val_loss,
                            best_validation_loss,
                            epochs_without_improvement,
                            classifier.classifier,
                            early_stopping_min_delta,
                        )
                        if improved_state is not None:
                            best_model_state = improved_state
                        elif epochs_without_improvement >= early_stopping_patience:
                            logger.info(f"Early Stopping nach Epoche {epoch + 1}; beste Gewichte werden wiederhergestellt.")
                            break

                if early_stopping and best_model_state is not None:
                    classifier.classifier.load_state_dict(best_model_state)

                classifier.is_trained = True
                cv_results = None
            else:
                logger.info("Starte Transformer Fine-Tuning...")
                import os

                if classifier.is_trained and classifier.method == "transformer":
                    logger.info("Setze Training des geladenen Transformer-Modells fort.")
                    # Die Gewichte sind bereits in classifier.classifier geladen
                    classifier.classifier.to(device)
                else:
                    logger.info("Initialisiere neues Transformer-Modell.")
                    classifier.classifier = EmailTransformerClassifier(
                        args.embedding_model,
                        num_classes,
                        token=os.environ.get("HF_TOKEN"),
                        dropout_rate=dropout_rate if dropout_rate is not None else 0.1,
                    ).to(device)
                    classifier.embedding_model_name = args.embedding_model
                    from transformers import AutoTokenizer
                    classifier.tokenizer = AutoTokenizer.from_pretrained(
                        args.embedding_model,
                        token=os.environ.get("HF_TOKEN")
                    )

                # Tokenisierung Training
                logger.info(f"Tokenisiere {len(texts_train)} Texte für das Training...")
                enc_train = classifier.tokenizer(texts_train, truncation=True, padding=True, max_length=512, return_tensors="pt")
                dataset_train = TensorDataset(enc_train["input_ids"], enc_train["attention_mask"], torch.tensor(y_train))
                loader_train = DataLoader(dataset_train, batch_size=8, shuffle=True)

                # Tokenisierung Validation
                logger.info(f"Tokenisiere {len(texts_val)} Texte für die Validation...")
                enc_val = classifier.tokenizer(texts_val, truncation=True, padding=True, max_length=512, return_tensors="pt")
                dataset_val = TensorDataset(enc_val["input_ids"], enc_val["attention_mask"], torch.tensor(y_val))
                loader_val = DataLoader(dataset_val, batch_size=8)

                num_batches = len(loader_train)
                num_epochs = epochs if epochs is not None else 3
                learning_rate = learning_rate_argument if learning_rate_argument is not None else 2e-5
                if dropout_rate is not None and classifier.is_trained:
                    classifier.classifier.dropout.p = dropout_rate
                optimizer = torch.optim.AdamW(classifier.classifier.parameters(), lr=learning_rate)
                learning_rate_scheduler = create_learning_rate_scheduler(
                    learning_rate_scheduler_name,
                    optimizer,
                    num_epochs,
                )
                criterion = torch.nn.CrossEntropyLoss()
                best_validation_loss = float("inf")
                epochs_without_improvement = 0
                best_model_state = None

                for epoch in range(num_epochs):
                    classifier.classifier.train()
                    logger.info(f"Starte Epoche {epoch+1}/{num_epochs}...")
                    total_train_loss = 0
                    for i, batch in enumerate(loader_train):
                        optimizer.zero_grad()
                        input_ids, mask, targets = [t.to(device) for t in batch]
                        outputs = classifier.classifier(input_ids, mask)
                        loss = criterion(outputs, targets)
                        loss.backward()
                        optimizer.step()
                        total_train_loss += loss.item()

                        if (i + 1) % 10 == 0 or (i + 1) == num_batches:
                            current_avg_loss = total_train_loss / (i + 1)
                            logger.info(f"Epoche {epoch+1}/{num_epochs}, Batch {i+1}/{num_batches}, Train Loss: {current_avg_loss:.4f}")

                    # Validation Loss am Ende der Epoche
                    classifier.classifier.eval()
                    total_val_loss = 0
                    with torch.no_grad():
                        for batch in loader_val:
                            input_ids, mask, targets = [t.to(device) for t in batch]
                            outputs = classifier.classifier(input_ids, mask)
                            loss = criterion(outputs, targets)
                            total_val_loss += loss.item()

                    avg_train_loss = total_train_loss / num_batches
                    avg_val_loss = total_val_loss / len(loader_val)
                    update_learning_rate_scheduler(
                        learning_rate_scheduler,
                        learning_rate_scheduler_name,
                        avg_val_loss,
                        optimizer,
                    )
                    logger.info(f"Epoche {epoch+1}/{num_epochs} abgeschlossen. Train Loss: {avg_train_loss:.4f}, Val Loss: {avg_val_loss:.4f}")
                    if early_stopping:
                        best_validation_loss, epochs_without_improvement, improved_state = update_early_stopping(
                            avg_val_loss,
                            best_validation_loss,
                            epochs_without_improvement,
                            classifier.classifier,
                            early_stopping_min_delta,
                        )
                        if improved_state is not None:
                            best_model_state = improved_state
                        elif epochs_without_improvement >= early_stopping_patience:
                            logger.info(f"Early Stopping nach Epoche {epoch + 1}; beste Gewichte werden wiederhergestellt.")
                            break

                if early_stopping and best_model_state is not None:
                    classifier.classifier.load_state_dict(best_model_state)

                classifier.is_trained = True
                cv_results = None # Keine CV für Transformer in diesem einfachen Loop
        else:
            # Merkmale extrahieren für klassische Modelle (auf VOLLSTÄNDIGEN Daten)
            X = classifier.get_features(texts, train=True)

            # GridSearchCV Setup
            if args.method == "randomforest":
                param_grid = {
                    'n_estimators': [50, 100, 200],
                    'max_depth': [None, 10, 20],
                    'criterion': ['gini']
                }
            else:  # xgboost
                param_grid = {
                    'n_estimators': [100, 200],
                    'max_depth': [2, 3],
                    'learning_rate': [0.1]
                }

            logger.info(f"Starte GridSearchCV mit 5-fold CV und 9 Experimenten für {args.method}...")
            grid_search = GridSearchCV(
                estimator=classifier.classifier,
                param_grid=param_grid,
                cv=5,
                scoring='accuracy',
                n_jobs=-1,
                verbose=1
            )

            grid_search.fit(X, y)

            logger.info(f"Beste Parameter: {grid_search.best_params_}")
            logger.info(f"Bester Score: {grid_search.best_score_:.4f}")

            # Bestes Modell in den Classifier übernehmen
            classifier.classifier = grid_search.best_estimator_
            classifier.is_trained = True

            if args.method != "transformer":
                # CV Ergebnisse für den Bericht vorbereiten
                cv_results = {
                    'best_params': grid_search.best_params_,
                    'best_score': grid_search.best_score_,
                    'results': grid_search.cv_results_
                }

        # Sicherstellen, dass Zielverzeichnis existiert
        model_file.parent.mkdir(parents=True, exist_ok=True)
        classifier.save(model_file)
        logger.info(f"Modell erfolgreich trainiert und unter {model_file} gespeichert.")

        # Evaluierung auf Trainings- und Validierungsdaten
        logger.info("Starte Evaluierung und Berichterstellung...")
        if args.method == "transformer":
            if _is_ollama_embedding_model(args.embedding_model):
                evaluate_and_save(
                    classifier,
                    texts_train,
                    labels_train,
                    model_file.parent,
                    prefix="train",
                    cv_results=cv_results,
                    embeddings=train_embeddings,
                )
                evaluate_and_save(
                    classifier,
                    texts_val,
                    labels_val,
                    model_file.parent,
                    prefix="val",
                    embeddings=val_embeddings,
                )
            else:
                evaluate_and_save(classifier, texts_train, labels_train, model_file.parent, prefix="train", cv_results=cv_results)
                evaluate_and_save(classifier, texts_val, labels_val, model_file.parent, prefix="val")
        else:
            evaluate_and_save(classifier, texts, labels, model_file.parent, prefix="train", cv_results=cv_results)

    except Exception as e:
        logger.error(f"Fehler beim Training: {e}")
        import traceback
        logger.error(traceback.format_exc())

if __name__ == "__main__":
    main()
