import embed_library
import numpy as np


def test_songs_are_compared_to_the_average_song():
    common = np.full(8, 100.0)  # every song has this in common
    a, b, c = np.eye(8)[:3]
    vectors = embed_library.compared_to_average(common + np.stack([a, a + 0.1 * b, c]))
    assert np.allclose(np.linalg.norm(vectors, axis=1), 1)
    assert vectors[0] @ vectors[1] > 0.9
    assert vectors[0] @ vectors[2] < 0
