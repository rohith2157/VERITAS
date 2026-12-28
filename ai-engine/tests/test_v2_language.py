"""The AI-writing heuristic and readability rules are English only. Other languages get no score."""

import pytest
from fastapi.testclient import TestClient

from main import app

client = TestClient(app)

OTHER_LANGUAGES = {
    "spanish": "El consenso distribuido permite que los nodos acuerden un valor. Los algoritmos como Raft eligen un líder. No es fácil de implementar en la práctica.",
    "hindi": "वितरित सहमति नोड्स को एक मान पर सहमत होने देती है। राफ्ट एक नेता चुनता है। यह आसान नहीं है।",
    "hinglish": "Yeh assignment bahut mushkil tha kyunki deadline kal thi. Maine raft ka code khud likha hai. Phir usko test kiya aur result sahi aaya.",
}
ENGLISH = "Distributed consensus lets a group of nodes agree on a value. Raft elects a leader that orders the log. It is not easy to implement this in practice."


@pytest.mark.parametrize("text", OTHER_LANGUAGES.values(), ids=OTHER_LANGUAGES.keys())
def test_other_languages_get_no_ai_or_readability_score(text):
    body = client.post("/api/v1/report/full", json={"text": text}).json()
    assert body["ai_forensics"]["ai_probability"] is None
    assert body["ai_forensics"]["sentence_analysis"] == []
    assert body["readability"]["fleschReadingEase"] is None


def test_english_prose_is_still_measured():
    body = client.post("/api/v1/report/full", json={"text": ENGLISH}).json()
    assert body["ai_forensics"]["ai_probability"] is not None
    assert body["readability"]["fleschReadingEase"] is not None
