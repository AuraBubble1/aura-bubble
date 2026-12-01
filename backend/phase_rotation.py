"""Broadband phase rotation of the known, digitally delayed ANC reference.

A symmetric time window around the delayed reference is already available in
history because the disturbance path has 85 ms of fixed digital pre-delay.
The centered Hilbert FIR therefore adds no further relative group delay.
The approximation is designed for the low-frequency disturbance band, not DC.
"""
import numpy as np

HALF_WINDOW = 1024
_taps = np.arange(-HALF_WINDOW, HALF_WINDOW + 1)
HILBERT = np.zeros(len(_taps), dtype=float)
_odd = (_taps % 2 != 0)
HILBERT[_odd] = 2.0 / (np.pi * _taps[_odd])
HILBERT *= np.hamming(len(_taps))


def quadrature_block(history, cursor, back, count):
    """Return Hilbert-transformed delayed samples with fractional interpolation."""
    positions = cursor - back + np.arange(-HALF_WINDOW, count + HALF_WINDOW)
    indices = np.floor(positions).astype(np.int64)
    fraction = positions - indices
    ring = np.asarray(history)
    samples = ring[indices % len(ring)] * (1 - fraction)
    samples += ring[(indices + 1) % len(ring)] * fraction
    return np.convolve(samples, HILBERT, mode='valid')
