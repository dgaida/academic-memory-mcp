"""Tests für die Klassifikator-Auswertung und ihre NiceGUI-Hilfsfunktionen."""

from pathlib import Path
from unittest.mock import MagicMock

import numpy as np

from email_classifier.analysis import DatasetEvaluation, evaluate_dataset
from email_classifier.scripts.evaluate import get_worst_classes
from email_classifier.scripts.train import update_early_stopping


def test_get_worst_classes_orders_by_f1_score() -> None:
    """Prüft, dass höchstens fünf Klassen mit dem kleinsten F1-Wert geliefert werden."""
    labels = [f"Klasse{i}" for i in range(6)]
    actual = labels * 2
    predicted = labels + ["Klasse0"] * 6

    result = get_worst_classes(actual, predicted, labels)

    assert len(result) == 5
    assert result == sorted(
        result,
        key=lambda item: (item["f1_score"], item["recall"], item["precision"], item["class_name"]),
    )
    assert all(item["support"] == 2 for item in result)


def test_evaluate_dataset_exposes_misclassified_files(tmp_path: Path) -> None:
    """Prüft Metriken und Dateipfade für richtig und falsch klassifizierte Datenpunkte."""
    file_paths = [tmp_path / "mail-a.msg", tmp_path / "mail-b.msg"]
    classifier = MagicMock()
    classifier.preprocess_data_with_paths.return_value = (
        ["Text A", "Text B"],
        ["A", "B"],
        file_paths,
    )
    classifier.method = "randomforest"
    classifier.get_features.return_value = np.array([[1.0], [2.0]])
    classifier.classifier.predict.return_value = np.array([0, 0])
    classifier.classifier.predict_proba.return_value = np.array([[0.9, 0.1], [0.8, 0.2]])
    classifier.label_encoder.classes_ = np.array(["A", "B"])
    classifier.label_encoder.inverse_transform.side_effect = lambda values: np.array(["A", "B"])[values]

    result = evaluate_dataset(classifier, tmp_path)

    assert result.accuracy == 0.5
    assert result.rows[0]["correct"] is True
    assert result.rows[1]["correct"] is False
    assert result.rows[1]["file_path"] == str(file_paths[1])
    assert next(item for item in result.class_metrics if item["class_name"] == "B")["errors"] == 1


def test_gui_chart_options_contain_all_classes() -> None:
    """Prüft, dass Klassenmetriken und Konfusionsmatrix vollständig visualisiert werden."""
    from scripts.classifier_analysis_gui_nicegui import (
        build_class_chart_options,
        build_confusion_chart_options,
    )

    evaluation = DatasetEvaluation(
        rows=[],
        class_metrics=[
            {"class_name": "A", "precision": 1.0, "recall": 0.5, "f1_score": 0.67, "support": 2, "errors": 1},
            {"class_name": "B", "precision": 0.5, "recall": 1.0, "f1_score": 0.67, "support": 1, "errors": 0},
        ],
        confusion_matrix=[[1, 1], [0, 1]],
        class_names=["A", "B"],
        accuracy=2 / 3,
    )

    class_options = build_class_chart_options(evaluation)
    confusion_options = build_confusion_chart_options(evaluation)

    assert class_options["yAxis"]["data"] == ["A", "B"]
    assert len(class_options["series"]) == 3
    assert confusion_options["xAxis"]["data"] == ["A", "B"]
    assert len(confusion_options["series"][0]["data"]) == 4


def test_update_early_stopping_tracks_improvements() -> None:
    """Prüft die Gewichtsübernahme und den Zähler für Early Stopping."""
    model = MagicMock()
    model.state_dict.return_value = {"weight": np.array([1.0])}

    best_loss, stale_epochs, model_state = update_early_stopping(
        validation_loss=0.5,
        best_validation_loss=0.8,
        epochs_without_improvement=2,
        model=model,
        minimum_delta=0.01,
    )
    unchanged_loss, incremented_epochs, unchanged_state = update_early_stopping(
        validation_loss=0.51,
        best_validation_loss=best_loss,
        epochs_without_improvement=stale_epochs,
        model=model,
        minimum_delta=0.01,
    )

    assert best_loss == 0.5
    assert stale_epochs == 0
    assert model_state is not None
    assert unchanged_loss == 0.5
    assert incremented_epochs == 1
    assert unchanged_state is None
