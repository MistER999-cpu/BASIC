# Tracksuit ad: reference replica

`ad.py` rebuilds the 13.67 s reference reel shot for shot with the 21 photos in
`../photos/`, French copy and the BASIC ESSENTIALS logo. Every camera move and
transition follows motion curves measured from the reference (phase correlation,
frame by frame), so the cuts land on the same beats of the 104 BPM track.

```bash
# stills at chosen times -> ../export/preview/
python3 ad.py preview 0.5 3.2 8.0

# full video; REF_VIDEO supplies the soundtrack (omit it for a silent render)
REF_VIDEO=/path/to/reference.mp4 python3 ad.py render ../export/out.mp4
```

A full render takes about 6 minutes on 4 cores (motion blur is real sub-frame
averaging, up to 40 sub-frames on the whips).

## What to edit

| Thing | Where in `ad.py` |
|---|---|
| Headline, caption, card words | `STACK`, `CAPTION`, `WORD1`, `WORD2` |
| Photo in each slot | `A_IMG`, `B_IMG`, `CAROUSEL`, `CARD1`, `CARD2`, `FINAL`, `WALL_POOL` |
| Crop of a photo in cards and the wall | `CROP45` (centre x, centre y, width) |
| Carousel framing | zoom and focus in `CAROUSEL` |
| Blur strength per section | `shutter()` |

All text stays above `SAFE_BOTTOM` (80.5 % of the height), so the Reels caption
and the "Shop now" button never cover it.

`assets/logo_*_mask.png` are 8x smooth-edged masks rebuilt from the logo PNG.
The full mask uses a low threshold so the thin ESSENTIALS strokes survive.
