"""Tests für die Klassifikator-Auswertung und ihre NiceGUI-Hilfsfunktionen."""

from pathlib import Path
from unittest.mock import MagicMock, patch

import numpy as np

from email_classifier.analysis import (
    DatasetEvaluation,
    evaluate_dataset,
    get_dataset_embedding_cache_path,
    predict_texts,
)
from email_classifier.scripts.evaluate import get_worst_classes
from email_classifier.scripts.evaluate import evaluate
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


def test_move_test_email_to_training_preserves_relative_folder(tmp_path: Path) -> None:
    """Prüft das Verschieben einer Test-Mail inklusive Inbox-Unterordner."""
    from scripts.classifier_analysis_gui_nicegui import move_test_email_to_training

    test_path = tmp_path / "test"
    training_path = tmp_path / "train"
    source_path = test_path / "Klasse A" / "Inbox" / "mail.msg"
    source_path.parent.mkdir(parents=True)
    source_path.write_text("mail", encoding="utf-8")

    destination_path = move_test_email_to_training(
        source_path,
        test_path,
        training_path,
        "Klasse A",
    )

    assert destination_path == training_path / "Klasse A" / "Inbox" / "mail.msg"
    assert destination_path.read_text(encoding="utf-8") == "mail"
    assert not source_path.exists()


def test_move_test_email_to_training_rejects_file_outside_class(tmp_path: Path) -> None:
    """Prüft, dass keine beliebige Datei außerhalb der Testklasse verschoben wird."""
    import pytest

    from scripts.classifier_analysis_gui_nicegui import move_test_email_to_training

    source_path = tmp_path / "outside.msg"
    source_path.write_text("mail", encoding="utf-8")

    with pytest.raises(ValueError, match="liegt nicht in der Testklasse"):
        move_test_email_to_training(
            source_path,
            tmp_path / "test",
            tmp_path / "train",
            "Klasse A",
        )

    assert source_path.exists()


def test_move_test_email_to_training_rejects_parent_class(tmp_path: Path) -> None:
    """Prüft, dass ein Klassenname keine Navigation ins Elternverzeichnis erlaubt."""
    import pytest

    from scripts.classifier_analysis_gui_nicegui import move_test_email_to_training

    source_path = tmp_path / "mail.msg"
    source_path.write_text("mail", encoding="utf-8")

    with pytest.raises(ValueError, match="Ungültiger Klassenname"):
        move_test_email_to_training(
            source_path,
            tmp_path / "test",
            tmp_path / "train",
            "..",
        )


def test_move_email_to_class_preserves_dataset_and_relative_folder(
    tmp_path: Path,
) -> None:
    """Prüft eine Labelkorrektur unter Beibehaltung der Unterstruktur."""
    from scripts.classifier_analysis_gui_nicegui import move_email_to_class

    dataset_path = tmp_path / "train"
    source_path = dataset_path / "Alte Klasse" / "SentItems" / "mail.msg"
    source_path.parent.mkdir(parents=True)
    source_path.write_text("mail", encoding="utf-8")

    destination_path = move_email_to_class(
        source_path,
        dataset_path,
        "Alte Klasse",
        "Neue Klasse",
    )

    assert destination_path == dataset_path / "Neue Klasse" / "SentItems" / "mail.msg"
    assert destination_path.read_text(encoding="utf-8") == "mail"
    assert not source_path.exists()


def test_move_email_to_class_rejects_same_class(tmp_path: Path) -> None:
    """Prüft, dass eine Verschiebung in dieselbe Klasse abgelehnt wird."""
    import pytest

    from scripts.classifier_analysis_gui_nicegui import move_email_to_class

    source_path = tmp_path / "test" / "Klasse A" / "Inbox" / "mail.msg"
    source_path.parent.mkdir(parents=True)
    source_path.write_text("mail", encoding="utf-8")

    with pytest.raises(ValueError, match="unterschiedlich"):
        move_email_to_class(
            source_path,
            tmp_path / "test",
            "Klasse A",
            "Klasse A",
        )

    assert source_path.exists()


def test_move_email_to_class_does_not_overwrite_target(tmp_path: Path) -> None:
    """Prüft, dass eine bereits vorhandene Zieldatei nicht überschrieben wird."""
    import pytest

    from scripts.classifier_analysis_gui_nicegui import move_email_to_class

    dataset_path = tmp_path / "test"
    source_path = dataset_path / "Klasse A" / "Inbox" / "mail.msg"
    target_path = dataset_path / "Klasse B" / "Inbox" / "mail.msg"
    source_path.parent.mkdir(parents=True)
    target_path.parent.mkdir(parents=True)
    source_path.write_text("source", encoding="utf-8")
    target_path.write_text("target", encoding="utf-8")

    with pytest.raises(FileExistsError, match="Zieldatei existiert"):
        move_email_to_class(
            source_path,
            dataset_path,
            "Klasse A",
            "Klasse B",
        )

    assert source_path.read_text(encoding="utf-8") == "source"
    assert target_path.read_text(encoding="utf-8") == "target"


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


def test_dataset_embedding_cache_paths_are_separate(tmp_path: Path) -> None:
    """Prüft kompatiblen Trainingscache und separaten Testcache."""
    model_path = tmp_path / "email_classifier_transformer.pkl"

    train_cache = get_dataset_embedding_cache_path(
        model_path,
        "embeddinggemma-2:270m",
        "train",
    )
    test_cache = get_dataset_embedding_cache_path(
        model_path,
        "embeddinggemma-2:270m",
        "test",
    )

    assert train_cache.name == (
        "email_classifier_transformer_embeddinggemma_2_270m_embedding_cache.pkl"
    )
    assert test_cache.name == (
        "email_classifier_transformer_test_embeddinggemma_2_270m_embedding_cache.pkl"
    )
    assert train_cache != test_cache


def test_predict_texts_uses_persistent_ollama_cache(tmp_path: Path) -> None:
    """Prüft, dass die Analyse Ollama-Embeddings über den Cache abruft."""
    classifier = MagicMock()
    classifier.method = "transformer"
    classifier.uses_ollama_embeddings = True
    classifier.classifier = MagicMock()
    classifier.classifier.to.return_value = classifier.classifier
    classifier.classifier.return_value = __import__("torch").tensor([[2.0, 1.0]])
    classifier.get_cached_ollama_embeddings.return_value = np.array(
        [[0.1, 0.2]],
        dtype=np.float32,
    )
    classifier.label_encoder.inverse_transform.return_value = np.array(["A"])
    cache_path = tmp_path / "test_cache.pkl"

    predictions, _ = predict_texts(
        classifier,
        ["Text"],
        embedding_cache_path=cache_path,
    )

    classifier.get_cached_ollama_embeddings.assert_called_once_with(["Text"], cache_path)
    classifier.get_ollama_embeddings.assert_not_called()
    assert predictions == ["A"]


def test_evaluate_uses_same_test_cache_as_gui(tmp_path: Path) -> None:
    """Prüft, dass CLI-Evaluierung und GUI denselben Test-Cache verwenden."""
    model_path = tmp_path / "email_classifier_transformer.pkl"
    model_path.touch()
    test_path = tmp_path / "test"
    test_path.mkdir()
    classifier = MagicMock()
    classifier.method = "transformer"
    classifier.uses_ollama_embeddings = True
    classifier.embedding_model_name = "embeddinggemma-2:270m"
    classifier.preprocess_data.return_value = (["Text A"], ["A"])
    classifier.label_encoder.classes_ = np.array(["A"])
    expected_cache_path = get_dataset_embedding_cache_path(
        model_path,
        classifier.embedding_model_name,
        "test",
    )

    with patch(
        "email_classifier.scripts.evaluate.EmailClassifier",
        return_value=classifier,
    ), patch(
        "email_classifier.scripts.evaluate.predict_texts",
        return_value=(["A"], np.array([[1.0]])),
    ) as predict_mock, patch(
        "email_classifier.scripts.evaluate.plt.savefig"
    ):
        evaluate(model_path, test_path)

    predict_mock.assert_called_once_with(
        classifier,
        ["Text A"],
        embedding_cache_path=expected_cache_path,
    )
