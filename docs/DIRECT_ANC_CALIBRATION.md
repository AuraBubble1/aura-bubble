# Direct ANC calibration

The direct reference uses the known digital disturbance signal, independently
of the Smart microphone and optional soundscape. The user intensity control
scales the configured full-intensity gain linearly from zero to the saved
maximum. It does not change the disturbance speaker volume.

## Administrator controls

Open the administrator HTTPS app on port 8445, sign in, and expand **Direct ANC
calibration**. Change settings and select **Apply & save calibration**. The
settings are shared across modes and persisted in `backend/data/custom.json`
for compatibility with existing installations. Existing gain, delay and
filter settings remain unchanged on update. The new phase defaults to 180°.

| Parameter | Range | Meaning |
|---|---|---|
| Gain at 100% | −30 to +9 dB | Digital reference amplitude multiplier at full intensity |
| Reference phase | 0 to 360° | 180° inverts the reference; other angles rotate its phase |
| Relative delay | −10 to +10 ms | Negative leads the disturbance; positive lags it |
| Low-pass | 0 to 6000 Hz | Zero bypasses the ANC-only filter |

Gain is applied before output limiting. The UI displays the equivalent
amplitude ratio before filtering. At 0 dB and 100% intensity, the ideal
unfiltered digital signals have the same magnitude; at −6 dB the anti-signal
has about half the magnitude. A phase rotation other than 0° or 180° uses a
centered 2049-tap Hamming-windowed Hilbert FIR approximation on the existing
reference history. It is not a measured acoustic transfer-function correction.
A fixed 85 ms digital reference pre-delay allows positive and negative offsets.

## Safe measurement procedure

1. Use the direct path, turn optional soundscapes OFF, select the 100 Hz test
   signal and start with low physical amplifier volume. Keep the listening
   position and microphone fixed. Do not enable Smart during this test.
2. Measure disturbance alone with user intensity 0%. Use a calibrated meter
   if absolute SPL is required. The phone is a relative comparison only.
3. Set phase initially to 180°, delay to zero, and gain conservatively low.
   Set user intensity to 100% at low physical amplifier volume.
4. Adjust gain, relative delay and phase in small increments and measure again.
   Stop immediately if level increases sharply or audio becomes uncomfortable.
5. Seek the minimum measured combined level, rather than the loudest
   anti-speaker output. Repeat with representative disturbance presets. Save
   the best verified compromise. Do not assume a single setting cancels all
   frequencies or all positions.

100% intensity is a calibrated maximum output target, not a claim of 100%
acoustic attenuation. Loudspeaker response, spatial propagation, clipping,
reflections, amplifier gain, and measurement position affect the result.
The internal I²S microphone is not needed for the direct path.
