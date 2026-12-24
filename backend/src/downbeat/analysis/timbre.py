"""What a song sounds like, as 14 numbers that can be compared between songs.

Spectral contrast is the distance in dB between the loud and the quiet parts of the
spectrum in 7 frequency bands. Clear notes give a high contrast, noise and distortion a low
one. We keep the mean and the spread of each band over the louder half of the song.
"""

import numpy as np

FRAME, HOP = 2048, 1024  # samples


def measure_timbre(mono: np.ndarray, sr: int) -> np.ndarray:
    import librosa  # part of the ml group

    spectrum = np.abs(librosa.stft(mono, n_fft=FRAME, hop_length=HOP))
    contrast = librosa.feature.spectral_contrast(S=spectrum, sr=sr)
    power = (spectrum**2).sum(axis=0)
    loud = contrast[:, power >= np.median(power)]
    return np.concatenate([loud.mean(axis=1), loud.std(axis=1)])
