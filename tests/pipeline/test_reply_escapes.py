"""Row R121: a backslash that is no JSON escape (LaTeX in a claim) stopped a whole chapter's source review."""
from pipeline import replies

BS = chr(92)


def test_a_stray_backslash_is_kept_and_the_reply_is_read():
    data, _ = replies.read_object('{"s": "a ' + BS + 'underline b ' + BS + 'u12"}')
    assert data == {"s": "a " + BS + "underline b " + BS + "u12"}


def test_valid_escapes_are_unchanged():
    data, _ = replies.read_object('{"s": "' + BS + 'u0398 ' + BS + BS + 'x ' + BS + 'n ' + BS + '"q' + BS + '""}')
    assert data == {"s": "Θ " + BS + "x \n \"q\""}
