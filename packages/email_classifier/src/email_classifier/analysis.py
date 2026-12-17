"""Gemeinsame Auswertungsfunktionen für E-Mail-Klassifikationsdatensätze."""

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import torch
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix
from torch.utils.data import DataLoader, TensorDataset

from email_classifier.engine import EmailClassifier, OllamaEmbeddingClassifier
from mcp_university.utils.torch_utils import get_device


@dataclass
class DatasetEvaluation:
    """Enthält Vorhersagen und aggregierte Metriken eines Datensatzes.

    Attributes:
        rows: Einzelne Datenpunkte mit tatsächlicher und vorhergesagter Klasse.
        class_metrics: Precision, Recall und F1-Wert je Klasse.
        confusion_matrix: Konfusionsmatrix als verschachtelte Liste.
        class_names: Reihenfolge der Klassen in Metriken und Konfusionsmatrix.
        accuracy: Gesamtgenauigkeit.
    """

    rows: list[dict[str, Any]]
    class_metrics: list[dict[str, Any]]
    confusion_matrix: list[list[int]]
    class_names: list[str]
    accuracy: float


def predict_texts(classifier: EmailClassifier, texts: list[str]) -> tuple[list[str], np.ndarray]:
    """Klassifiziert mehrere bereits formatierte E-Mail-Texte batchweise.

    Args:
        classifier: Geladener und trainierter E-Mail-Klassifikator.
        texts: Formatierte E-Mail-Texte.

    Returns:
        Tuple aus vorhergesagten Klassenlabels und Wahrscheinlichkeitsmatrix.
    """
    if classifier.method != "transformer":
        features = classifier.get_features(texts, train=False)
        prediction_indices = classifier.classifier.predict(features).astype(int)
        probabilities = classifier.classifier.predict_proba(features)
    else:
        device = get_device()
        classifier.classifier.to(device)
        classifier.classifier.eval()
        logits_batches = []
        with torch.no_grad():
            if isinstance(classifier.classifier, OllamaEmbeddingClassifier) or classifier.uses_ollama_embeddings:
                embeddings = classifier.get_ollama_embeddings(texts)
                loader = DataLoader(
                    TensorDataset(torch.tensor(embeddings, dtype=torch.float32)),
                    batch_size=32,
                )
                for (batch_embeddings,) in loader:
                    logits_batches.append(classifier.classifier(batch_embeddings.to(device)).cpu())
            else:
                encodings = classifier.tokenizer(
                    texts,
                    truncation=True,
                    padding=True,
                    max_length=512,
                    return_tensors="pt",
                )
                loader = DataLoader(
                    TensorDataset(encodings["input_ids"], encodings["attention_mask"]),
                    batch_size=8,
                )
                for input_ids, attention_mask in loader:
                    logits_batches.append(
                        classifier.classifier(input_ids.to(device), attention_mask.to(device)).cpu()
                    )
        probabilities = torch.softmax(torch.cat(logits_batches), dim=1).numpy()
        prediction_indices = np.argmax(probabilities, axis=1)

    predictions = [
        str(label)
        for label in classifier.label_encoder.inverse_transform(prediction_indices)
    ]
    return predictions, np.asarray(probabilities)


def evaluate_dataset(classifier: EmailClassifier, dataset_path: Path) -> DatasetEvaluation:
    """Wertet alle lesbaren MSG-Dateien eines Trainings- oder Testdatensatzes aus.

    Args:
        classifier: Geladener und trainierter E-Mail-Klassifikator.
        dataset_path: Verzeichnis mit einem Unterordner je tatsächlicher Klasse.

    Returns:
        Vollständige Datensatz-Auswertung für Konsole oder GUI.

    Raises:
        ValueError: Wenn der Datensatz keine lesbaren E-Mails enthält.
    """
    texts, actual_labels, file_paths = classifier.preprocess_data_with_paths(dataset_path)
    if not texts:
        raise ValueError(f"Keine lesbaren MSG-Dateien in {dataset_path} gefunden.")

    predicted_labels, probabilities = predict_texts(classifier, texts)
    class_names = [str(class_name) for class_name in classifier.label_encoder.classes_]
    report = classification_report(
        actual_labels,
        predicted_labels,
        labels=class_names,
        output_dict=True,
        zero_division=0,
    )
    rows = []
    for row_index, (file_path, actual_label, predicted_label) in enumerate(
        zip(file_paths, actual_labels, predicted_labels),
        start=1,
    ):
        predicted_index = class_names.index(predicted_label)
        rows.append(
            {
                "id": row_index,
                "file_name": file_path.name,
                "file_path": str(file_path),
                "actual_class": actual_label,
                "predicted_class": predicted_label,
                "confidence": float(probabilities[row_index - 1][predicted_index]),
                "correct": actual_label == predicted_label,
                "text": texts[row_index - 1],
            }
        )

    class_metrics = [
        {
            "class_name": class_name,
            "precision": float(report[class_name]["precision"]),
            "recall": float(report[class_name]["recall"]),
            "f1_score": float(report[class_name]["f1-score"]),
            "support": int(report[class_name]["support"]),
            "errors": sum(1 for row in rows if row["actual_class"] == class_name and not row["correct"]),
        }
        for class_name in class_names
        if int(report[class_name]["support"]) > 0
    ]
    matrix = confusion_matrix(actual_labels, predicted_labels, labels=class_names)
    return DatasetEvaluation(
        rows=rows,
        class_metrics=class_metrics,
        confusion_matrix=matrix.astype(int).tolist(),
        class_names=class_names,
        accuracy=float(accuracy_score(actual_labels, predicted_labels)),
    )
