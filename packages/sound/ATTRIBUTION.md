# Shutter sound recordings — sources and licences

`SOUND.PATCH` embeds no audio. It plays user-supplied WAV files
from `SHUTTER\1.WAV` .. `5.WAV` at the card root (8–96 kHz,
mono or stereo; see `sound_pkg.py`), so any recording of your
own works and nothing below is required to build or use the
package. No audio files are included in this repository.

The four recordings this project was developed and tested with
come from Freesound. If you use them, download them from the
source pages, keep the attribution, and respect each licence —
in particular the Canon AE-1 recording is **non-commercial
only**, so a card image or release containing it must not be
sold or used commercially.

| Slot | Recording | Author | Source | Licence (as recorded when downloaded) |
| --- | --- | --- | --- | --- |
| 1 | Hasselblad 500CM shutter (96 kHz/24-bit mono) | tim.kahn | https://freesound.org/people/tim.kahn/sounds/155758/ | CC BY 4.0 |
| 2 | Hasselblad shutter 1/500 s (48 kHz/24-bit mono) | Tormy | https://freesound.org/people/Tormy/sounds/788789/ | CC BY 4.0 |
| 3 | Canon AE-1 shutter press and film advance (44.1 kHz/16-bit mono) | timjpower | https://freesound.org/people/timjpower/sounds/98238/ | **CC BY-NC 4.0** |
| 4 | Nikon FM2 (44.1 kHz/16-bit stereo) | hmilleo | https://freesound.org/people/hmilleo/sounds/412546/ | CC0 |

Licences above are as recorded at download time (December 2026); check the source page before redistributing,
as Freesound licences can be changed by the uploader for future
downloads. Slot order is the one `make_shutter_wavs.py` produces.

`make_shutter_wavs.py` in this directory rebuilds the four
48 kHz card files from the original downloads (same segments,
silence gaps and durations as the project's edits, 2 ms edge
fades, peak-normalized). It is optional: the package decodes
and resamples in camera, so unedited short WAVs also work.
Local copies of the downloads and card files may be kept in
`local/` in this directory (card files in `local/SHUTTER/`);
that directory is excluded from version control and the
repository provides no audio.
