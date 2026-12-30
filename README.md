# miniaudio_player_assets

A **copyright-free / public-domain** multi-format audio catalog, artwork dataset, HLS test bundle, and edge-case fixture repository powering automated testing and the Studio Master Console example app of [`miniaudio_player`](https://github.com/chomusuke-mk/miniaudio_player).

- **License**: Public Domain ([The Unlicense](./LICENSE)) — generated copyright-free audio stems & procedural artwork variants.
- **Submodule mount path**: `example/assets/music/` inside `miniaudio_player` (no duplicated binaries elsewhere, no Git LFS).
- **GitHub compatibility**: All **30** canonical tracks keep their **original untrimmed durations** (`~154.2 s` – `~183.0 s`) while staying strictly below GitHub's 100 MB single-file limit (`~685 MiB` total across all subdirectories; largest single file is the mono DSD64 `.dff` track at `59.62 MiB`).

---

## Using as a Submodule in `miniaudio_player`

When cloning `miniaudio_player`, initialize the submodule at `example/assets/music/`:

```bash
git submodule update --init example/assets/music
```

For automated test contracts and suite-specific invariants, see [`test/MANIFEST.md`](https://github.com/chomusuke-mk/miniaudio_player/blob/main/test/MANIFEST.md) in the parent repository.

---

## Repository Structure

```text
example/assets/music/
├── README.md                  # This catalog & generator reference
├── LICENSE                    # Public-domain dedication (The Unlicense)
├── 01_Apex_Momentum.mp3       # Root files (01..25, 27, 29, 30): loaded automatically
├── ...                        # by Flutter's AssetManifest in example/pubspec.yaml
├── 29_駆け抜けて、この空を.dsf
├── 30_Where_the_Torrent_Ceases.dff
├── covers/                    # 120 extracted .mp4 frame JPEGs + procedural PNG/WebP artwork
├── hls/                       # 41 files: 2 VOD playlists (clear + AES-128), 38 .ts segments, 1 .key (7.57 MiB)
├── library/                   # 50 short 3.5s clips across 5 formats for latency benchmarks (13.33 MiB)
├── scripts/                   # Reproducible pipeline (build_assets.py) & C DSD64 encoders (wav_to_dsf.c, wav_to_dff.c)
└── tripartite/                # 6 malformed/edge-case stream & metadata fixtures (41.36 MiB)
```

---

## 30-Format & Variant Catalog

Each of the 30 songs maps **1-to-1** to a distinct container, codec, sample rate, bit depth, or Unicode filename edge case:

| #   | Filename                                         | Container                 | Codec / Variant                       | Sample Rate | Ch  | Duration | Size      | Notes & Embedded Metadata                                                       |
| :-- | :----------------------------------------------- | :------------------------ | :------------------------------------ | :---------- | :-- | :------- | :-------- | :------------------------------------------------------------------------------ |
| 01  | `01_Apex_Momentum.mp3`                           | MPEG-1 Audio (`.mp3`)     | MP3 (`libmp3lame`)                    | 48000 Hz    | 2   | ~176.8 s | 4.17 MiB  | ID3v2 + 4 `APIC` covers (`161,876 B` head), ReplayGain, extended tags, chapters |
| 02  | `02_Bailando_con_tu_recuerdo.opus`               | Ogg Opus (`.opus`)        | Opus (`libopus`)                      | 48000 Hz    | 2   | ~179.3 s | 2.16 MiB  | Vorbis Comments + `METADATA_BLOCK_PICTURE` + ReplayGain tags                    |
| 03  | `03_Before_The_Dawn_cbr_noxing.mp3`              | MPEG-1 Audio (`.mp3`)     | MP3 CBR (No Xing header)              | 44100 Hz    | 1   | ~180.0 s | 2.78 MiB  | Mono upmix & CBR duration estimation without Xing/VBRI frame                    |
| 04  | `04_Belaya_Tishina.flac`                         | FLAC (`.flac`)            | FLAC 24-bit Lossless                  | 48000 Hz    | 2   | ~178.8 s | 34.00 MiB | Vorbis Comments UTF-8, non-CDDA `CUESHEET`, 3 `PICTURE` blocks, extended tags   |
| 05  | `05_Burning_in_the_Electric_Light.ogg`           | Ogg (`.ogg`)              | Vorbis                                | 48000 Hz    | 2   | ~178.7 s | 2.73 MiB  | Ogg Vorbis demuxing, Vorbis Comments + multi-picture                            |
| 06  | `06_Calculated_Motion_aac.m4a`                   | ISO MP4/M4A (`.m4a`)      | AAC-LC (`+faststart`)                 | 48000 Hz    | 2   | ~179.9 s | 4.37 MiB  | iTunes `ilst` atoms + dual `covr` artwork                                       |
| 07  | `07_Fevered_Strings_alac.m4a`                    | ISO MP4/M4A (`.m4a`)      | ALAC Lossless (`+faststart`)          | 48000 Hz    | 2   | ~175.5 s | 19.72 MiB | Apple Lossless in M4A + iTunes `ilst`/`covr`                                    |
| 08  | `08_Firelight_Promise_24bit_mono.wav`            | RIFF WAVE (`.wav`)        | PCM 24-bit LE                         | 48000 Hz    | 1   | ~179.1 s | 24.63 MiB | Mono 24-bit normalization + `LIST/INFO` & `ID3` chunks                          |
| 09  | `09_Flesh_and_Chrome.wv`                         | WavPack (`.wv`)           | WavPack Lossless                      | 48000 Hz    | 2   | ~182.7 s | 22.46 MiB | `WavpackReader` + full APEv2 tags & binary covers                               |
| 10  | `10_La_cicatriz_del_andén.aac`                   | AAC ADTS (`.aac`)         | AAC-LC elemental                      | 48000 Hz    | 2   | ~170.7 s | 3.92 MiB  | Compact ID3v2.3 header (`<2.5 KB`) prepended to ADTS + UTF-8 path (`é`)         |
| 11  | `11_Mar_de_cristal.mka`                          | Matroska Audio (`.mka`)   | FLAC                                  | 48000 Hz    | 2   | ~180.9 s | 19.34 MiB | `ffmpeg` muxed + `mkvpropedit` XML tags, chapters & MJPEG/PNG attachments       |
| 12  | `12_Mi_más_bonita_coincidencia_24bit_stereo.wav` | RIFF WAVE (`.wav`)        | PCM 24-bit LE                         | 44100 Hz    | 2   | ~181.4 s | 45.82 MiB | Stereo 24-bit WAV (<50 MB) + `LIST/INFO`, `ID3` & accents                       |
| 13  | `13_Overture_for_the_Floor.webm`                 | WebM (`.webm`)            | Opus                                  | 48000 Hz    | 2   | ~180.9 s | 2.13 MiB  | WebM container + global XML tags applied via `mkvpropedit`                      |
| 14  | `14_Painting_the_Sky.mkv`                        | Matroska Video (`.mkv`)   | Opus + H.264 + MJPEG                  | 48000 Hz    | 2   | ~179.2 s | 2.28 MiB  | Audio extraction from `.mkv` with video track + attachments                     |
| 15  | `15_Resting_At_Your_Feet.mp2`                    | MPEG-1 Audio (`.mp2`)     | MP2 Layer II                          | 48000 Hz    | 2   | ~165.3 s | 3.82 MiB  | MPEG-1 Audio Layer II + ID3v2                                                   |
| 16  | `16_Ribbons_on_Anchors.oga`                      | Ogg Audio (`.oga`)        | Vorbis                                | 48000 Hz    | 2   | ~170.1 s | 2.77 MiB  | `.oga` extension + Vorbis Comments & artwork                                    |
| 17  | `17_Running_To_Meet_The_Sun.wav`                 | RIFF WAVE (`.wav`)        | PCM 16-bit LE                         | 48000 Hz    | 2   | ~154.2 s | 28.30 MiB | Baseline 16-bit WAV, ReplayGain, `LIST/INFO` + `ID3`                            |
| 18  | `18_Running_With_Daylight.aif`                   | Apple AIFF (`.aif`)       | PCM 16-bit BE                         | 48000 Hz    | 2   | ~172.3 s | 31.59 MiB | `FORM/AIFF` with `NAME`, `AUTH`, `(c)`, `ANNO`, and `ID3` chunks                |
| 19  | `19_Spin_Me_In_The_Dark.rf64`                    | EBU RF64 (`.rf64`)        | PCM 16-bit LE                         | 48000 Hz    | 2   | ~181.2 s | 33.22 MiB | 64-bit WAVE (`RF64`/`ds64`/`bext`/`LIST INFO`/`ID3`)                            |
| 20  | `20_Swallowing_This_Glitter_Pill.w64`            | Sony Wave64 (`.w64`)      | PCM 16-bit LE                         | 48000 Hz    | 2   | ~159.1 s | 29.14 MiB | 64-bit GUID `riff` container with `list` and `id3` chunks                       |
| 21  | `21_The_Great_Equalizer.bwf`                     | Broadcast Wave (`.bwf`)   | PCM 16-bit LE (`bext`)                | 48000 Hz    | 2   | ~160.5 s | 29.41 MiB | Broadcast Wave Format (`bext` metadata) + `LIST/INFO` + `ID3`                   |
| 22  | `22_The_Midnight_Pursuit.rifx`                   | RIFF Big-Endian (`.rifx`) | PCM 16-bit BE                         | 48000 Hz    | 2   | ~175.7 s | 32.24 MiB | Big-endian `RIFX`/`WAVE` container + `LIST/INFO` + `ID3`                        |
| 23  | `23_Tracing_Lines.aifc`                          | Apple AIFF-C (`.aifc`)    | PCM 16-bit BE                         | 48000 Hz    | 2   | ~179.1 s | 32.82 MiB | `FORM/AIFC` + `FVER` + IFF metadata + `ID3`                                     |
| 24  | `24_Tracks_Into_The_Dawn.aiff`                   | Apple AIFF (`.aiff`)      | PCM 16-bit BE                         | 48000 Hz    | 2   | ~183.0 s | 33.56 MiB | `.aiff` extension variant with IFF chunks + `ID3`                               |
| 25  | `25_Velocity_of_One.ape`                         | Monkey's Audio (`.ape`)   | APE (`MAC`)                           | 44100 Hz    | 2   | ~181.3 s | 19.70 MiB | Encoded via `mac`, full APEv2 tags (90 keys + 2 covers)                         |
| 26  | `hls/26_Where_Miracles_Start_aes.m3u8`           | HLS VOD (`.m3u8`)         | AES-128-CBC AAC (`19` `.ts` + `.key`) | 48000 Hz    | 2   | ~180 s   | —\*       | `#EXT-X-KEY:METHOD=AES-128` parser & crypto fixture                             |
| 27  | `27_¡Yo_me_opongo_.caf`                          | Apple Core Audio (`.caf`) | PCM 16-bit BE                         | 48000 Hz    | 2   | ~177.1 s | 32.43 MiB | `caff` container with `info` chunk & Unicode (`¡`) path                         |
| 28  | `hls/28_Разводят_мосты.m3u8`                     | HLS VOD (`.m3u8`)         | Clear AAC (`19` `.ts`)                | 48000 Hz    | 2   | ~180.5 s | —\*       | VOD MPEG-TS playlist + Cyrillic UTF-8 filename                                  |
| 29  | `29_駆け抜けて、この空を.dsf`                    | Sony DSF (`.dsf`)         | DSD64 PDM (1-bit → 88.2 kHz PCM)      | 2822400 Hz  | 1   | ~176.5 s | 59.38 MiB | Mono DSD64 (<100 MB), trailing ID3v2.4 (`83` keys), Japanese UTF-8 path         |
| 30  | `30_Where_the_Torrent_Ceases.dff`                | Philips DSDIFF (`.dff`)   | DSD64 PDM (1-bit → 88.2 kHz PCM)      | 2822400 Hz  | 1   | ~177.0 s | 59.62 MiB | Mono DSD64 (<100 MB), trailing `DIIN`/`COMT` + ID3v2.4 (`83` keys)              |

\* *`hls/` contains `41` files totaling `7.57 MiB` across both playlists (`26_Where_Miracles_Start_aes.m3u8`, `28*Разводят*мосты.m3u8`), `26_Where_Miracles_Start.key`, and all `19 + 19` MPEG-2 TS segments.*

---

## Auxiliary Subdirectories

- **`covers/`** (`120` files): Up to 4 artwork images per track — `_front.jpg` (512×512 frame extracted from `.mp4`), plus procedurally generated `_back.png`, `_icon32.png`, and `_leaflet.webp` variants.
- **`tripartite/`** (`6` files, `41.36 MiB`): Targeted container/buffer edge cases:
  - `giant_cover.mp3`: `APIC` PNG cover > 360 KB (`3.9 MiB`).
  - `giant_cover.flac`: Compact 15s FLAC with 1024×1024 `image/png` `PICTURE` block (`Giant 1024x1024 Cover`, `1.16 MB`).
  - `eof_chirp.mp3`: Mono CBR MP3 with trailing APEv2/ID3v1 tags seeded with false `0xFF 0xFB` syncwords (`2.8 MiB`).
  - `non_faststart.m4a`: Reordered MP4 layout (`ftyp` + `free` + `mdat` + trailing `5,898 B` `moov`, `493 KiB`).
  - `trailing_chunks.wav`: 24-bit mono WAV with trailing `LIST/INFO` (`INAM: Trailing Chunk Artist`, `25 MiB`).
  - `head_3mb_tail_25kb.mp3`: `3.15 MB` `PRIV` ID3v2.3 head + full mono CBR audio + `~25 KB` APEv2/ID3v1 tail (`5.8 MiB`).
- **`library/`** (`50` files, `13.33 MiB`): Deterministic `3.5 s` clips (`sample_01`..`sample_10` across `opus/`, `m4a/`, `mp3/`, `wav/`, `flac/`) for p95 open & seek latency benchmarks.
- **`scripts/`** (`3` files):
  - [`scripts/build_assets.py`](./scripts/build_assets.py): Full asset pipeline (FFmpeg, `mutagen`, `Pillow`, `mkvpropedit`, `mac`, `wav_to_dsf`, and `wav_to_dff`).
  - [`scripts/wav_to_dsf.c`](./scripts/wav_to_dsf.c): 2nd-order Sigma-Delta PDM modulator encoding mono/stereo WAV into LSB-first Sony `.dsf` (DSD64).
  - [`scripts/wav_to_dff.c`](./scripts/wav_to_dff.c): 2nd-order Sigma-Delta PDM modulator encoding mono/stereo WAV into MSB-first Philips DSDIFF v1.5 `.dff` (DSD64).

---

## Rebuilding from Source Stems

Requires `ffmpeg`/`ffprobe`, `python3` (`mutagen`, `Pillow`), `mkvtoolnix` (`mkvpropedit`), a C compiler (`cc`), and Monkey's Audio (`mac`):

```bash
cc -O3 -o /tmp/wav_to_dsf scripts/wav_to_dsf.c -lm
cc -O3 -o /tmp/wav_to_dff scripts/wav_to_dff.c -lm
python3 scripts/build_assets.py \
  --source-dir /path/to/copyright_free_stems \
  --out-dir . \
  --dsf-bin /tmp/wav_to_dsf \
  --dff-bin /tmp/wav_to_dff \
  --mac-bin mac
```
