from app.main import classify


def test_classify():
    assert classify("This is good") == "positive"
    assert classify("Hello") == "neutral"
