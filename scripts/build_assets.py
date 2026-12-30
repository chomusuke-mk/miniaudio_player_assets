#!/usr/bin/env python3
"""Reproducible copyright-free audio & artwork asset pipeline for miniaudio_player_assets.

Reads the 29 generated royalty-free tracks (MP3 + MP4) from SOURCE_DIR and builds:
- 27 unique root format/variant fixtures directly inside OUT_DIR
- 2 HLS playlists (+ .ts segments & AES-128-CBC key) in OUT_DIR/hls/
- 6 edge-case buffer fixtures in OUT_DIR/tripartite/
- 50 compact benchmark fixtures (opus, m4a, mp3, wav, flac) in OUT_DIR/library/
- Extracted .mp4 cover art & procedurally generated artwork variants in OUT_DIR/covers/

Requires: ffmpeg, ffprobe, mkvmerge, mkvpropedit, mac (Monkey's Audio CLI), sox_ng,
python3 with mutagen and Pillow.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import io
import json
import math
import os
import random
import shutil
import struct
import subprocess
import sys
import tempfile
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from urllib.parse import quote

from PIL import Image, ImageDraw, ImageFilter, ImageFont
import mutagen
from mutagen.apev2 import APEv2, APEValue, BINARY as APE_BINARY
from mutagen.dsf import DSF
from mutagen.flac import CueSheet, FLAC, Picture
from mutagen.id3 import (
    APIC,
    CHAP,
    COMM,
    CTOC,
    CTOCFlags,
    Encoding,
    ID3,
    PRIV,
    TALB,
    TBPM,
    TCAT,
    TCOM,
    TCON,
    TCOP,
    TDES,
    TDOR,
    TDRC,
    TDRL,
    TENC,
    TEXT,
    TGID,
    TIT1,
    TIT2,
    TIT3,
    TKEY,
    TKWD,
    TLAN,
    TMED,
    TMOO,
    TOFN,
    TOLY,
    TOWN,
    TPE1,
    TPE2,
    TPE3,
    TPE4,
    TPOS,
    TPUB,
    TRCK,
    TSRC,
    TSSE,
    TSST,
    TXXX,
    USLT,
    WCOM,
    WCOP,
    WFED,
    WOAF,
    WOAR,
    WOAS,
    WORS,
    WPAY,
    WPUB,
)
from mutagen.mp3 import MP3
from mutagen.mp4 import MP4, MP4Cover, MP4FreeForm
from mutagen.oggopus import OggOpus
from mutagen.oggvorbis import OggVorbis
from mutagen.aiff import AIFF
from mutagen.wave import WAVE
from mutagen.wavpack import WavPack


SCRIPT_DIR = Path(__file__).resolve().parent
DEFAULT_SOURCE_DIR = Path("/home/javier/Descargas/generated")
DEFAULT_OUT_DIR = SCRIPT_DIR.parent
REPO_ROOT = DEFAULT_OUT_DIR.parent.parent.parent
MAC_BIN_DEFAULT = REPO_ROOT / "temp" / "monkeys-audio" / "build" / "mac"
SOX_NG_DEFAULT = shutil.which("sox_ng") or "sox_ng"

# Fixed W64 GUID suffixes defined by Sony Wave64 specification
W64_GUID_TAIL_FMT = bytes.fromhex("f3acd3118cd100c04f8edb8a")
W64_GUID_TAIL_STD = bytes.fromhex("2bcf9111a5d628db04c10000")


@dataclass(frozen=True)
class TrackSpec:
    idx: int
    src_base: str
    out_rel: str
    kind: str
    trim_sec: Optional[float]
    artist: str
    title: str
    album: str
    genre: str
    year: int
    bpm: int
    key: str
    mood: str
    lang: str
    lyrics: str


TRACKS: List[TrackSpec] = [
    TrackSpec(1, "Apex_Momentum", "01_Apex_Momentum.mp3", "mp3_vbr_max", None,
              "Elena Vance", "Apex Momentum", "Kinetic Landscapes", "Electronic", 2026, 128, "Am", "Energetic", "eng",
              "[00:04.00]Rise through electric haze\n[00:16.00]Pulse locks the midnight maze\n[00:32.00]Apex momentum never fades"),
    TrackSpec(2, "Bailando_con_tu_recuerdo", "02_Bailando_con_tu_recuerdo.opus", "opus", None,
              "Mateo Valdés", "Bailando con tu recuerdo", "Noches de Brisa", "Latin Pop", 2025, 102, "Dm", "Nostalgic", "spa",
              "[00:05.00]Bajo luces suaves vuelve tu voz\n[00:18.00]Bailando lento entre el reloj\n[00:35.00]Tu recuerdo marca el compás"),
    TrackSpec(3, "Before_The_Dawn", "03_Before_The_Dawn_cbr_noxing.mp3", "mp3_cbr_mono_noxing", None,
              "Clara Lindqvist", "Before The Dawn", "Radiant Horizons", "Progressive House", 2025, 124, "F#m", "Uplifting", "eng",
              "Silent streets before the dawn, silver embers linger on."),
    TrackSpec(4, "Belaya_Tishina", "04_Belaya_Tishina.flac", "flac_24", None,
              "Dmitri Volkov", "Белая тишина (Belaya Tishina)", "За краем веков", "Russian Folk-Ballad", 2024, 84, "Cm", "Serene", "rus",
              "Снег ложится на поля, спит под небом тишина."),
    TrackSpec(5, "Burning_in_the_Electric_Light", "05_Burning_in_the_Electric_Light.ogg", "ogg_vorbis", None,
              "The Meridian Echo", "Burning in the Electric Light", "After the Glare", "Alternative Rock", 2025, 136, "Em", "Driving", "eng",
              "[00:08.00]Static hums beneath the wire\n[00:24.00]Burning bright in neon fire"),
    TrackSpec(6, "Calculated_Motion", "06_Calculated_Motion_aac.m4a", "m4a_aac", None,
              "Kairo Tanaka", "Calculated Motion", "Active State", "Glitch Pop", 2026, 118, "Gm", "Focused", "eng",
              "Every step computed clean, shifting light behind the screen."),
    TrackSpec(7, "Fevered_Strings", "07_Fevered_Strings_alac.m4a", "m4a_alac", None,
              "Aria Montgomery", "Fevered Strings", "The Kinetic Suite", "Symphonic House", 2025, 122, "Bm", "Dramatic", "eng",
              "Velvet bows cut through the floor as brass awakens."),
    TrackSpec(8, "Firelight_Promise", "08_Firelight_Promise_24bit_mono.wav", "wav_24_mono", None,
              "Nolan Reid", "Firelight Promise", "Midnight Solstice", "Progressive House", 2025, 120, "G", "Warm", "eng",
              "Hold the ember till the morning rain."),
    TrackSpec(9, "Flesh_and_Chrome", "09_Flesh_and_Chrome.wv", "wavpack", None,
              "Vespera 9", "Flesh and Chrome", "Velvet Machine", "Melodic Techno", 2026, 130, "C#m", "Industrial", "eng",
              "Alloy skin meets human pulse in silver haze."),
    TrackSpec(10, "La_cicatriz_del_andén", "10_La_cicatriz_del_andén.aac", "adts_aac_id3", None,
              "Lucía Benítez", "La cicatriz del andén", "Viajeros del tiempo perdido", "Theatrical Art-Rock", 2024, 96, "Am", "Melancholic", "spa",
              "Último tren sin equipaje en el andén gris."),
    TrackSpec(11, "Mar_de_cristal", "11_Mar_de_cristal.mka", "mka_flac", None,
              "Camila Solís", "Mar de cristal", "Arquitectura de luz", "Melodic House", 2025, 121, "D", "Ethereal", "spa",
              "Reflejos azules sobre el agua inmóvil."),
    TrackSpec(12, "Mi_más_bonita_coincidencia", "12_Mi_más_bonita_coincidencia_24bit_stereo.wav", "wav_24_stereo", None,
              "Julián Cabrera", "Mi más bonita coincidencia", "Cielo de Febrero", "Bachata", 2025, 132, "Bb", "Romantic", "spa",
              "Entre mil calles te volví a encontrar sin avisar."),
    TrackSpec(13, "Overture_for_the_Floor", "13_Overture_for_the_Floor.webm", "webm_opus", None,
              "Studio Monochrome", "Overture for the Floor", "Concrete Conservatory", "Melodic Progressive House", 2026, 125, "F", "Atmospheric", "eng",
              "Echoes rise from timber vaults."),
    TrackSpec(14, "Painting_the_Sky", "14_Painting_the_Sky.mkv", "mkv_av", None,
              "Sora Takashi", "Painting the Sky", "Prism Flight", "Melodic Future Bass", 2026, 142, "Ab", "Euphoric", "eng",
              "Brushstrokes of violet scatter over clouds."),
    TrackSpec(15, "Resting_At_Your_Feet", "15_Resting_At_Your_Feet.mp2", "mp2", None,
              "Helena Novak", "Resting At Your Feet", "Cathedral Of Silence", "Dark Art Pop", 2024, 78, "Eb", "Solemn", "eng",
              "Stone arches keep every whispered vow."),
    TrackSpec(16, "Ribbons_on_Anchors", "16_Ribbons_on_Anchors.oga", "oga_vorbis", None,
              "Yuki Fujimoto", "Ribbons on Anchors", "Glitter & Grit", "Kawaii Future Bass", 2026, 150, "E", "Playful", "eng",
              "Silk knots trailing deep below azure tides."),
    TrackSpec(17, "Running_To_Meet_The_Sun", "17_Running_To_Meet_The_Sun.wav", "wav_16_stereo", None,
              "Caleb Mercer", "Running To Meet The Sun", "Westbound Narratives", "Modern Americana", 2024, 112, "C", "Hopeful", "eng",
              "Dusty highways open golden before sunrise."),
    TrackSpec(18, "Running_With_Daylight", "18_Running_With_Daylight.aif", "aif", None,
              "Noah Lind", "Running With Daylight", "Calculated Motion", "Electro House", 2025, 128, "Gm", "Kinetic", "eng",
              "Chasing shadows off asphalt lanes."),
    TrackSpec(19, "Spin_Me_In_The_Dark", "19_Spin_Me_In_The_Dark.rf64", "rf64", None,
              "Mireia Costa", "Spin Me In The Dark", "The Midnight Ballroom", "Melodic House", 2025, 122, "Bm", "Hypnotic", "eng",
              "Mirrorballs turning slow across velvet walls."),
    TrackSpec(20, "Swallowing_This_Glitter_Pill", "20_Swallowing_This_Glitter_Pill.w64", "w64", None,
              "Koko Arakawa", "Swallowing This Glitter Pill", "Curated Facades", "Kawaii Future Bass", 2026, 148, "Db", "Bright", "eng",
              "Sugar glass shimmers in synthlight."),
    TrackSpec(21, "The_Great_Equalizer", "21_The_Great_Equalizer.bwf", "bwf", None,
              "Victor Kestrel", "The Great Equalizer", "Broadcast Masters", "Synthwave", 2025, 116, "Dm", "Bold", "eng",
              "Balanced faders across the open frequency."),
    TrackSpec(22, "The_Midnight_Pursuit", "22_The_Midnight_Pursuit.rifx", "rifx", None,
              "Clara Rostova", "The Midnight Pursuit", "Bravura Nocturnes", "Romantic Classical", 2023, 94, "Cm", "Intense", "eng",
              "Nocturnal strings sprint under moonlit arches."),
    TrackSpec(23, "Tracing_Lines", "23_Tracing_Lines.aifc", "aifc", None,
              "Owen Gallagher", "Tracing Lines", "Midnight Horizon", "Melodic House", 2025, 123, "Em", "Reflective", "eng",
              "Drawing constellations on foggy glass."),
    TrackSpec(24, "Tracks_Into_The_Dawn", "24_Tracks_Into_The_Dawn.aiff", "aiff", None,
              "Rafael Ortega", "Tracks Into The Dawn", "Horizon Velocity", "Melodic Progressive House", 2026, 126, "Am", "Driving", "eng",
              "Steel rails gleam in first violet light."),
    TrackSpec(25, "Velocity_of_One", "25_Velocity_of_One.ape", "ape", None,
              "Lucas Moreau", "Velocity of One", "Radiant Motion", "Melodic Electro House", 2025, 128, "F#m", "Propulsive", "eng",
              "Single trajectory past acoustic barriers."),
    TrackSpec(26, "Where_Miracles_Start", "hls/26_Where_Miracles_Start_aes.m3u8", "hls_aes", None,
              "Sofia Lind", "Where Miracles Start", "Apex of Light", "Progressive House", 2026, 128, "G", "Transcendent", "eng",
              "Encrypted beams opening to morning air."),
    TrackSpec(27, "¡Yo_me_opongo_", "27_¡Yo_me_opongo_.caf", "caf", None,
              "Gabriel Peña", "¡Yo me opongo!", "Sentimientos de Amargue", "Bachata", 2024, 130, "Am", "Passionate", "spa",
              "¡Yo me opongo a olvidarte en silencio!"),
    TrackSpec(28, "Разводят_мосты", "hls/28_Разводят_мосты.m3u8", "hls_clear", None,
              "Анна Крылова", "Разводят мосты", "Городские сны", "Russian Estrada", 2025, 92, "Em", "Lyrical", "rus",
              "Над Невой разводят мосты до рассвета."),
    TrackSpec(29, "駆け抜けて、この空を", "29_駆け抜けて、この空を.dsf", "dsf", None,
              "桜庭 凛 (Rin Sakuraba)", "駆け抜けて、この空を", "光のまにまに", "J-Pop", 2026, 138, "D", "Soaring", "jpn",
              "蒼い風を切って、どこまでも駆け抜ける！"),
    TrackSpec(30, "Where_the_Torrent_Ceases", "30_Where_the_Torrent_Ceases.dff", "dff", None,
              "Soren Lindholm", "Where the Torrent Ceases", "Between the Rain and Light", "Orchestral Cinematic", 2026, 98, "Dm", "Cinematic", "eng",
              "[00:06.00]Beyond the raging waters the valley holds its breath\n[00:24.00]Where the torrent ceases, golden stillness wakes"),
]


def build_dff_chunk(fourcc: bytes, payload: bytes) -> bytes:
    pad = b"\x00" if (len(payload) & 1) else b""
    return fourcc + struct.pack(">Q", len(payload)) + payload + pad


def run(cmd: List[str], check: bool = True, capture: bool = False) -> subprocess.CompletedProcess:
    return subprocess.run(
        cmd,
        check=check,
        stdout=subprocess.PIPE if capture else subprocess.DEVNULL,
        stderr=subprocess.PIPE if capture else subprocess.DEVNULL,
    )


def get_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for p in (
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    ):
        if os.path.isfile(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def safe_ascii_text(s: str) -> str:
    return "".join(ch if 32 <= ord(ch) < 127 else "?" for ch in s)


def extract_and_generate_covers(
    spec: TrackSpec, src_mp4: Path, covers_dir: Path, tmp_dir: Path
) -> Dict[str, Path]:
    """Extracts static MP4 frame and builds procedural artwork variants (Back/Icon/Leaflet)."""
    slug = f"{spec.idx:02d}_{spec.src_base}"
    front_full_tmp = tmp_dir / f"{slug}_front_full.jpg"
    front_jpg = covers_dir / f"{slug}_front.jpg"
    back_png = covers_dir / f"{slug}_back.png"
    icon32_png = covers_dir / f"{slug}_icon32.png"
    leaflet_webp = covers_dir / f"{slug}_leaflet.webp"

    run(["ffmpeg", "-y", "-i", str(src_mp4), "-vframes", "1", "-q:v", "2", str(front_full_tmp)])

    base_img = Image.open(front_full_tmp).convert("RGB")
    # Store curated 512x512 front cover in covers/ (~35-65 KB each) so covers/ remains compact
    # Note: Track 14 keeps >= 100 KB full cover for MKV pre-cluster attachment boundary test
    front_512 = base_img.resize((512, 512), Image.Resampling.LANCZOS)
    front_512.save(front_jpg, format="JPEG", quality=88, optimize=True)

    # 1. Back cover PNG (512x512 stylized graphic card built from rotated cover + rings + text)
    back = base_img.resize((512, 512), Image.Resampling.BILINEAR).rotate(180)
    back = back.filter(ImageFilter.GaussianBlur(radius=14))
    overlay = Image.new("RGBA", (512, 512), (16, 18, 28, 185))
    back_rgba = Image.alpha_composite(back.convert("RGBA"), overlay)
    draw = ImageDraw.Draw(back_rgba)

    rng = random.Random(spec.idx * 7919)
    accent = (rng.randint(90, 255), rng.randint(110, 240), rng.randint(150, 255), 220)
    # Vinyl/studio geometric accents
    for r in (210, 175, 140, 62):
        draw.ellipse((256 - r, 256 - r, 256 + r, 256 + r), outline=(accent[0], accent[1], accent[2], 70), width=2)
    draw.rectangle((28, 28, 484, 484), outline=accent, width=3)

    f_lg = get_font(26)
    f_md = get_font(18)
    f_sm = get_font(14)
    draw.text((48, 48), f"TRACK #{spec.idx:02d}  //  {spec.kind.upper()}", fill=accent, font=f_sm)
    draw.text((48, 84), safe_ascii_text(spec.title)[:30], fill=(245, 248, 255, 255), font=f_lg)
    draw.text((48, 122), f"Artist: {safe_ascii_text(spec.artist)}", fill=(205, 215, 235, 255), font=f_md)
    draw.text((48, 152), f"Album:  {safe_ascii_text(spec.album)}", fill=(175, 185, 210, 255), font=f_md)
    draw.text((48, 412), f"{spec.genre}  |  {spec.year}  |  {spec.bpm} BPM  |  Key {spec.key}", fill=(220, 230, 245, 255), font=f_sm)
    # Stylized mini barcode at bottom-right
    bx = 340
    for i in range(28):
        w = 2 if (i + spec.idx) % 3 else 4
        draw.rectangle((bx, 434, bx + w, 466), fill=(235, 240, 250, 220))
        bx += w + 2
    back_rgba.convert("RGB").save(back_png, format="PNG", optimize=True)

    # 2. Crisp 32x32 Icon PNG (PictureType.icon)
    icon_img = base_img.resize((32, 32), Image.Resampling.LANCZOS)
    idraw = ImageDraw.Draw(icon_img)
    idraw.rectangle((0, 0, 31, 31), outline=accent[:3], width=2)
    icon_img.save(icon32_png, format="PNG", optimize=True)

    # 3. Widescreen 640x360 Leaflet Page WebP (PictureType.leafletPage)
    bg_wide = base_img.resize((640, 360), Image.Resampling.BILINEAR).filter(ImageFilter.GaussianBlur(radius=18))
    wide_rgba = Image.alpha_composite(bg_wide.convert("RGBA"), Image.new("RGBA", (640, 360), (14, 16, 26, 190)))
    thumb = base_img.resize((220, 220), Image.Resampling.LANCZOS)
    wide_rgba.paste(thumb, (36, 70))
    wdraw = ImageDraw.Draw(wide_rgba)
    wdraw.rectangle((35, 69, 256, 290), outline=accent, width=2)
    wdraw.text((284, 78), "MINIAUDIO PLAYER // STUDIO EDITION", fill=accent, font=f_sm)
    wdraw.text((284, 112), safe_ascii_text(spec.title)[:24], fill=(250, 250, 255, 255), font=f_lg)
    wdraw.text((284, 152), safe_ascii_text(spec.artist), fill=(200, 212, 232, 255), font=f_md)
    wdraw.text((284, 184), f"Format Variant: {spec.out_rel}", fill=(165, 180, 205, 255), font=f_sm)
    # Waveform motif
    for i in range(44):
        amp = int(8 + 26 * abs(math.sin((i + spec.idx) * 0.45)))
        x0 = 284 + i * 7
        wdraw.rectangle((x0, 255 - amp, x0 + 4, 255 + amp), fill=accent)
    wide_rgba.convert("RGB").save(leaflet_webp, format="WEBP", quality=84)

    return {
        "front_full": front_full_tmp,
        "front": front_jpg,
        "back": back_png,
        "icon32": icon32_png,
        "leaflet": leaflet_webp,
    }


def measure_replaygain(wav_path: Path) -> Tuple[str, str]:
    """Computes genuine ReplayGain track gain & peak using ffmpeg ebur128 filter."""
    proc = subprocess.run(
        ["ffmpeg", "-hide_banner", "-i", str(wav_path), "-af", "ebur128=peak=true", "-f", "null", "-"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    integrated = -14.0
    true_peak_db = -1.0
    for line in proc.stderr.splitlines():
        s = line.strip()
        if s.startswith("I:") and "LUFS" in s:
            try:
                integrated = float(s.split()[1])
            except Exception:
                pass
        elif s.startswith("Peak:") and "dBFS" in s:
            try:
                true_peak_db = float(s.split()[1])
            except Exception:
                pass
    gain_db = -18.0 - integrated
    linear_peak = 10.0 ** (true_peak_db / 20.0)
    return f"{gain_db:+.2f} dB", f"{linear_peak:.6f}"


def extended_tag_values(spec: TrackSpec, track_count: int) -> Dict[str, str]:
    """Generates deterministic realistic values for all 63 ExtendedMetadata fields."""
    seed = hashlib.sha256(f"{spec.idx}:{spec.src_base}".encode()).hexdigest()
    mb_rec = str(uuid.UUID(seed[:32]))
    mb_trk = str(uuid.UUID(hashlib.md5(f"t:{seed}".encode()).hexdigest()))
    mb_rel = str(uuid.UUID(hashlib.md5(f"r:{seed}".encode()).hexdigest()))
    mb_rgp = str(uuid.UUID(hashlib.md5(f"g:{seed}".encode()).hexdigest()))
    mb_art = str(uuid.UUID(hashlib.md5(f"a:{seed}".encode()).hexdigest()))
    mb_raa = str(uuid.UUID(hashlib.md5(f"aa:{seed}".encode()).hexdigest()))
    mb_wrk = str(uuid.UUID(hashlib.md5(f"w:{seed}".encode()).hexdigest()))
    acoust_id = str(uuid.UUID(hashlib.md5(f"ac:{seed}".encode()).hexdigest()))

    return {
        "MUSICBRAINZ_TRACKID": mb_rec,
        "MUSICBRAINZ_RELEASETRACKID": mb_trk,
        "MUSICBRAINZ_ALBUMID": mb_rel,
        "MUSICBRAINZ_RELEASEGROUPID": mb_rgp,
        "MUSICBRAINZ_ARTISTID": mb_art,
        "MUSICBRAINZ_ALBUMARTISTID": mb_raa,
        "MUSICBRAINZ_WORKID": mb_wrk,
        "RELEASETYPE": "Album",
        "ACOUSTID_ID": acoust_id,
        "ACOUSTID_FINGERPRINT": f"AQADt{seed[:28]}_CC0_MINIAUDIO_{spec.idx:02d}",
        "ISRC": f"ZZCHM26{spec.idx:05d}",
        "BARCODE": f"00000000{spec.idx:04d}",
        "CATALOGNUMBER": f"MAP-CAT-{spec.idx:03d}",
        "ARRANGER": "Lukas Lind",
        "CONDUCTOR": "Nadia Alverez",
        "DIRECTOR": "Taro Watanabe",
        "ENGINEER": "Javier Studio Lab",
        "LYRICIST": spec.artist,
        "DJMIXER": "DJ Chomusuke",
        "MIXER": "Mina Solberg",
        "PERFORMER": f"{spec.artist} (Synth & Vocals)",
        "PRODUCER": "Chomusuke Production",
        "PUBLISHER": "Chomusuke Open Audio Press",
        "LABEL": "Chomusuke Open Records",
        "REMIXER": "Studio DSP Rework",
        "WRITER": spec.artist,
        "COMPOSER": spec.artist,
        "ORIGLYRICIST": spec.artist,
        "DATE": f"{spec.year}-05-15",
        "RELEASEDATE": f"{spec.year}-06-01",
        "ORIGINALDATE": f"{spec.year}-04-10",
        "INITIALKEY": spec.key,
        "COLOR": "Midnight Indigo",
        "MOOD": spec.mood,
        "WOAF": quote(f"https://github.com/chomusuke-mk/miniaudio_player_assets/blob/main/{spec.out_rel}", safe=":/?=&-_.~"),
        "WOAS": "https://github.com/chomusuke-mk/miniaudio_player",
        "WCOM": "https://pub.dev/packages/miniaudio_player",
        "WCOP": "https://creativecommons.org/publicdomain/zero/1.0/",
        "WOAR": "https://github.com/chomusuke-mk",
        "WORS": "https://chomusuke-mk.github.io/radio",
        "WPAY": "https://pub.dev/packages/miniaudio_player/license",
        "WPUB": "https://github.com/chomusuke-mk/miniaudio_player_assets",
        "COPYRIGHT": f"CC0 1.0 Public Domain Dedication ({spec.year}) Chomusuke Studio",
        "LICENSE": "CC0-1.0",
        "TDES": f"Copyright-free fixture #{spec.idx:02d} ({spec.kind}) for miniaudio_player testing.",
        "TCAT": "Audio Testing / DSP Showcase",
        "WFED": quote("https://raw.githubusercontent.com/chomusuke-mk/miniaudio_player_assets/main/hls/28_Разводят_мосты.m3u8", safe=":/?=&-_.~"),
        "TGID": f"miniaudio-fixture-{spec.idx:02d}-{spec.kind}",
        "TKWD": f"audio, rust, flutter, {spec.kind}, lossless-test",
        "TSST": "Disc 1: Format Coverage Suite",
        "SHOW": "Miniaudio Audio Showcase",
        "GROUPING": f"Miniaudio Format Matrix ({track_count} Tracks)",
        "SUBTITLE": f"[{spec.kind.upper()} Reference Edition]",
        "LANGUAGE": spec.lang,
        "SCRIPT": "Latn" if spec.idx not in (4, 28, 29) else ("Cyrl" if spec.idx in (4, 28) else "Jpan"),
        "ITUNESADVISORY": "0",
        "TOWN": "miniaudio_player Test Suite",
        "TOFN": f"{spec.src_base}.mp4",
        "TMED": "DIG",
        "ENCODEDBY": "miniaudio_player build_assets.py",
        "ENCODER": "FFmpeg + Mutagen + Pillow",
        "ENCODERSETTINGS": f"48kHz / Mastering Profile {spec.idx:02d}",
    }


def apply_id3_tags(
    id3: ID3,
    spec: TrackSpec,
    ext: Dict[str, str],
    rg_gain: str,
    rg_peak: str,
    covers: Dict[str, Path],
    duration_ms: int,
    full_four_pics: bool = True,
    compact_pic_only: bool = False,
) -> None:
    id3.clear()
    # 17 Core
    id3.add(TIT2(encoding=Encoding.UTF8, text=spec.title))
    id3.add(TPE1(encoding=Encoding.UTF8, text=spec.artist))
    id3.add(TALB(encoding=Encoding.UTF8, text=spec.album))
    id3.add(TPE2(encoding=Encoding.UTF8, text="Chomusuke Ensemble"))
    id3.add(TCON(encoding=Encoding.UTF8, text=spec.genre))
    id3.add(TDRC(encoding=Encoding.UTF8, text=ext["DATE"]))
    id3.add(TRCK(encoding=Encoding.UTF8, text=f"{spec.idx}/{len(TRACKS)}"))
    id3.add(TPOS(encoding=Encoding.UTF8, text="1/2"))
    id3.add(USLT(encoding=Encoding.UTF8, lang=spec.lang, desc="", text=spec.lyrics))
    id3.add(COMM(encoding=Encoding.UTF8, lang="eng", desc="", text=f"Royalty-free fixture {spec.out_rel} generated for miniaudio_player"))
    id3.add(TBPM(encoding=Encoding.UTF8, text=str(spec.bpm)))
    id3.add(TXXX(encoding=Encoding.UTF8, desc="REPLAYGAIN_TRACK_GAIN", text=rg_gain))
    id3.add(TXXX(encoding=Encoding.UTF8, desc="REPLAYGAIN_TRACK_PEAK", text=rg_peak))
    id3.add(TXXX(encoding=Encoding.UTF8, desc="REPLAYGAIN_ALBUM_GAIN", text=rg_gain))
    id3.add(TXXX(encoding=Encoding.UTF8, desc="REPLAYGAIN_ALBUM_PEAK", text=rg_peak))

    if compact_pic_only:
        id3.add(APIC(encoding=Encoding.UTF8, mime="image/png", type=1, desc="Compact Icon", data=covers["icon32"].read_bytes()))
        return

    # Extended Metadata (standard frames + TXXX fallbacks matching rust/src/metadata/mod.rs)
    id3.add(TSRC(encoding=Encoding.UTF8, text=ext["ISRC"]))
    id3.add(TPE3(encoding=Encoding.UTF8, text=ext["CONDUCTOR"]))
    id3.add(TEXT(encoding=Encoding.UTF8, text=ext["LYRICIST"]))
    id3.add(TPUB(encoding=Encoding.UTF8, text=ext["PUBLISHER"]))
    id3.add(TPE4(encoding=Encoding.UTF8, text=ext["REMIXER"]))
    id3.add(TCOM(encoding=Encoding.UTF8, text=ext["COMPOSER"]))
    id3.add(TOLY(encoding=Encoding.UTF8, text=ext["ORIGLYRICIST"]))
    id3.add(TDRL(encoding=Encoding.UTF8, text=ext["RELEASEDATE"]))
    id3.add(TDOR(encoding=Encoding.UTF8, text=ext["ORIGINALDATE"]))
    id3.add(TKEY(encoding=Encoding.UTF8, text=ext["INITIALKEY"]))
    id3.add(TMOO(encoding=Encoding.UTF8, text=ext["MOOD"]))
    id3.add(WOAF(url=ext["WOAF"]))
    id3.add(WOAS(url=ext["WOAS"]))
    id3.add(WCOM(url=ext["WCOM"]))
    id3.add(WCOP(url=ext["WCOP"]))
    id3.add(WOAR(url=ext["WOAR"]))
    id3.add(WORS(url=ext["WORS"]))
    id3.add(WPAY(url=ext["WPAY"]))
    id3.add(WPUB(url=ext["WPUB"]))
    id3.add(TCOP(encoding=Encoding.UTF8, text=ext["COPYRIGHT"]))
    id3.add(TOWN(encoding=Encoding.UTF8, text=ext["TOWN"]))
    id3.add(TDES(encoding=Encoding.UTF8, text=ext["TDES"]))
    id3.add(TCAT(encoding=Encoding.UTF8, text=ext["TCAT"]))
    id3.add(WFED(url=ext["WFED"]))
    id3.add(TGID(encoding=Encoding.UTF8, text=ext["TGID"]))
    id3.add(TKWD(encoding=Encoding.UTF8, text=ext["TKWD"]))
    id3.add(TSST(encoding=Encoding.UTF8, text=ext["TSST"]))
    id3.add(TIT1(encoding=Encoding.UTF8, text=ext["GROUPING"]))
    id3.add(TIT3(encoding=Encoding.UTF8, text=ext["SUBTITLE"]))
    id3.add(TLAN(encoding=Encoding.UTF8, text=ext["LANGUAGE"]))
    id3.add(TOFN(encoding=Encoding.UTF8, text=ext["TOFN"]))
    id3.add(TMED(encoding=Encoding.UTF8, text=ext["TMED"]))
    id3.add(TENC(encoding=Encoding.UTF8, text=ext["ENCODEDBY"]))
    id3.add(TSSE(encoding=Encoding.UTF8, text=ext["ENCODER"]))

    txxx_map = {
        "MusicBrainz Track Id": ext["MUSICBRAINZ_TRACKID"],
        "MusicBrainz Release Track Id": ext["MUSICBRAINZ_RELEASETRACKID"],
        "MusicBrainz Album Id": ext["MUSICBRAINZ_ALBUMID"],
        "MusicBrainz Release Group Id": ext["MUSICBRAINZ_RELEASEGROUPID"],
        "MusicBrainz Artist Id": ext["MUSICBRAINZ_ARTISTID"],
        "MusicBrainz Album Artist Id": ext["MUSICBRAINZ_ALBUMARTISTID"],
        "MusicBrainz Work Id": ext["MUSICBRAINZ_WORKID"],
        "MusicBrainz Album Type": ext["RELEASETYPE"],
        "Acoustid Id": ext["ACOUSTID_ID"],
        "Acoustid Fingerprint": ext["ACOUSTID_FINGERPRINT"],
        "BARCODE": ext["BARCODE"],
        "CATALOGNUMBER": ext["CATALOGNUMBER"],
        "ARRANGER": ext["ARRANGER"],
        "DIRECTOR": ext["DIRECTOR"],
        "ENGINEER": ext["ENGINEER"],
        "DJMIXER": ext["DJMIXER"],
        "MIXER": ext["MIXER"],
        "PERFORMER": ext["PERFORMER"],
        "PRODUCER": ext["PRODUCER"],
        "LABEL": ext["LABEL"],
        "WRITER": ext["WRITER"],
        "COLOR": ext["COLOR"],
        "LICENSE": ext["LICENSE"],
        "SHOW": ext["SHOW"],
        "SCRIPT": ext["SCRIPT"],
        "ITUNESADVISORY": ext["ITUNESADVISORY"],
        "ENCODERSETTINGS": ext["ENCODERSETTINGS"],
        # Custom tags preserved in AudioMetadata.customTags
        "STUDIO_ENGINE": "miniaudio_player",
        "ASSET_LICENSE": "CC0-1.0",
    }
    for k, v in txxx_map.items():
        id3.add(TXXX(encoding=Encoding.UTF8, desc=k, text=v))

    # Chapters (CHAP + CTOC)
    c1 = max(2500, duration_ms // 3)
    c2 = max(c1 + 2500, (duration_ms * 2) // 3)
    c3 = max(c2 + 1000, duration_ms)
    id3.add(CTOC(element_id="toc1", flags=CTOCFlags.TOP_LEVEL | CTOCFlags.ORDERED, child_element_ids=["chp1", "chp2", "chp3"], sub_frames=[TIT2(encoding=Encoding.UTF8, text="Table of Contents")]))
    id3.add(CHAP(element_id="chp1", start_time=0, end_time=c1, start_offset=0xFFFFFFFF, end_offset=0xFFFFFFFF, sub_frames=[TIT2(encoding=Encoding.UTF8, text="Intro & Theme")]))
    id3.add(CHAP(element_id="chp2", start_time=c1, end_time=c2, start_offset=0xFFFFFFFF, end_offset=0xFFFFFFFF, sub_frames=[TIT2(encoding=Encoding.UTF8, text="Main Progression")]))
    id3.add(CHAP(element_id="chp3", start_time=c2, end_time=c3, start_offset=0xFFFFFFFF, end_offset=0xFFFFFFFF, sub_frames=[TIT2(encoding=Encoding.UTF8, text="Climax & Outro")]))

    # Artwork
    id3.add(APIC(encoding=Encoding.UTF8, mime="image/jpeg", type=3, desc="Front Cover", data=covers["front"].read_bytes()))
    if full_four_pics:
        id3.add(APIC(encoding=Encoding.UTF8, mime="image/png", type=4, desc="Back Cover", data=covers["back"].read_bytes()))
        id3.add(APIC(encoding=Encoding.UTF8, mime="image/png", type=1, desc="32x32 Icon", data=covers["icon32"].read_bytes()))
        id3.add(APIC(encoding=Encoding.UTF8, mime="image/webp", type=5, desc="Leaflet Card", data=covers["leaflet"].read_bytes()))


def build_raw_id3_bytes(
    spec: TrackSpec,
    ext: Dict[str, str],
    rg_gain: str,
    rg_peak: str,
    covers: Dict[str, Path],
    duration_ms: int,
    v2_version: int = 4,
    full_four_pics: bool = False,
    compact_pic_only: bool = False,
) -> bytes:
    with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as tf:
        tmp_path = Path(tf.name)
    try:
        # Minimal valid MPEG frame so mutagen writes a standalone ID3 tag header cleanly
        tmp_path.write_bytes(b"\xff\xfb\x90\x00" + b"\x00" * 413)
        id3 = ID3()
        apply_id3_tags(id3, spec, ext, rg_gain, rg_peak, covers, duration_ms, full_four_pics, compact_pic_only)
        if v2_version == 3:
            id3.update_to_v23()
        id3.save(tmp_path, v2_version=v2_version, v1=0, padding=lambda _info: 0)
        raw = tmp_path.read_bytes()
        # Strip trailing synthetic MPEG frame
        if raw.startswith(b"ID3"):
            tag_size = (
                ((raw[6] & 0x7F) << 21)
                | ((raw[7] & 0x7F) << 14)
                | ((raw[8] & 0x7F) << 7)
                | (raw[9] & 0x7F)
            )
            return raw[: 10 + tag_size]
        return b""
    finally:
        tmp_path.unlink(missing_ok=True)


def build_vorbis_dict(spec: TrackSpec, ext: Dict[str, str], rg_gain: str, rg_peak: str, duration_ms: int) -> Dict[str, str]:
    c1 = max(2500, duration_ms // 3)
    c2 = max(c1 + 2500, (duration_ms * 2) // 3)
    fmt_ts = lambda ms: f"{ms // 3600000:02d}:{(ms % 3600000) // 60000:02d}:{(ms % 60000) / 1000.0:06.3f}"
    tags = {
        "TITLE": spec.title,
        "ARTIST": spec.artist,
        "ALBUM": spec.album,
        "ALBUMARTIST": "Chomusuke Ensemble",
        "GENRE": spec.genre,
        "DATE": ext["DATE"],
        "TRACKNUMBER": str(spec.idx),
        "TRACKTOTAL": str(len(TRACKS)),
        "DISCNUMBER": "1",
        "DISCTOTAL": "2",
        "LYRICS": spec.lyrics,
        "COMMENT": f"Royalty-free fixture {spec.out_rel} generated for miniaudio_player",
        "BPM": str(spec.bpm),
        "REPLAYGAIN_TRACK_GAIN": rg_gain,
        "REPLAYGAIN_TRACK_PEAK": rg_peak,
        "REPLAYGAIN_ALBUM_GAIN": rg_gain,
        "REPLAYGAIN_ALBUM_PEAK": rg_peak,
        "CHAPTER001": "00:00:00.000",
        "CHAPTER001NAME": "Intro & Theme",
        "CHAPTER002": fmt_ts(c1),
        "CHAPTER002NAME": "Main Progression",
        "CHAPTER003": fmt_ts(c2),
        "CHAPTER003NAME": "Climax & Outro",
        "STUDIO_ENGINE": "miniaudio_player",
    }
    tags.update(ext)
    return tags


def make_flac_picture(pic_path: Path, pic_type: int, mime: str, desc: str) -> Picture:
    data = pic_path.read_bytes()
    img = Image.open(io.BytesIO(data))
    p = Picture()
    p.type = pic_type
    p.mime = mime
    p.desc = desc
    p.width, p.height = img.size
    p.depth = 24
    p.colors = 0
    p.data = data
    return p


def build_riff_info_chunk(spec: TrackSpec, ext: Dict[str, str], big_endian: bool = False) -> bytes:
    pack32 = ">I" if big_endian else "<I"
    subchunks = []
    fields = [
        (b"INAM", spec.title),
        (b"IART", spec.artist),
        (b"IPRD", spec.album),
        (b"IGNR", spec.genre),
        (b"ICMT", f"Fixture {spec.out_rel} (CC0)"),
        (b"ICRD", ext["DATE"]),
        (b"ITRK", str(spec.idx)),
        (b"ICOP", ext["COPYRIGHT"]),
        (b"ISFT", ext["ENCODER"]),
        (b"IENG", ext["ENGINEER"]),
        (b"ISRC", ext["ISRC"]),
    ]
    for fid, val in fields:
        raw = val.encode("utf-8") + b"\x00"
        pad = b"\x00" if len(raw) % 2 else b""
        subchunks.append(fid + struct.pack(pack32, len(raw)) + raw + pad)
    info_body = b"INFO" + b"".join(subchunks)
    if len(info_body) % 2:
        info_body += b"\x00"
    return b"LIST" + struct.pack(pack32, len(info_body)) + info_body


def build_bext_chunk(spec: TrackSpec, ext: Dict[str, str]) -> bytes:
    def fixed(s: str, n: int) -> bytes:
        b = s.encode("utf-8")[:n]
        return b + b"\x00" * (n - len(b))

    payload = bytearray(602)
    payload[0:256] = fixed(f"{spec.title} - {spec.artist} ({spec.album})", 256)
    payload[256:288] = fixed(ext["ENCODEDBY"], 32)
    payload[288:320] = fixed(ext["CATALOGNUMBER"], 32)
    payload[320:330] = fixed(ext["DATE"][:10], 10)
    payload[330:338] = fixed("12:00:00", 8)
    struct.pack_into("<IIH", payload, 338, 0, 0, 2)  # TimeRef=0, Version=2
    coding = f"A=PCM,F=48000,W=16,M=stereo,T={ext['ENGINEER']}\r\n".encode("ascii")
    full = bytes(payload) + coding
    if len(full) % 2:
        full += b"\x00"
    return b"bext" + struct.pack("<I", len(full)) + full


def rebuild_riff_with_chunks(src_wav: Path, dst_wav: Path, extra_chunks: List[bytes], rf64: bool = False) -> None:
    """Copies RIFF/RF64 WAVE keeping core fmt/data/ds64 and appends metadata chunks cleanly."""
    data = src_wav.read_bytes()
    magic = data[:4]
    assert magic in (b"RIFF", b"RF64") and data[8:12] == b"WAVE"
    pos = 12
    kept = []
    ds64_idx = -1
    ds64_data_size = 0
    while pos + 8 <= len(data):
        cid = data[pos : pos + 4]
        csize = struct.unpack_from("<I", data, pos + 4)[0]
        body = data[pos + 8 : pos + 8 + csize]
        if cid in (b"fmt ", b"data", b"ds64", b"fact"):
            pad = b"\x00" if len(body) % 2 else b""
            chunk = cid + struct.pack("<I", len(body)) + body + pad
            if cid == b"ds64":
                ds64_idx = len(kept)
                if len(body) >= 16:
                    ds64_data_size = struct.unpack_from("<Q", body, 8)[0]
            kept.append(chunk)
        pos += 8 + ((csize + 1) & ~1)

    all_chunks = kept + extra_chunks
    body_bytes = b"WAVE" + b"".join(all_chunks)
    total_size = 8 + len(body_bytes)
    if rf64 and ds64_idx >= 0:
        # Patch ds64 riff_size (offset 8 in chunk = offset 0 of ds64 body)
        ds64_chunk = bytearray(all_chunks[ds64_idx])
        struct.pack_into("<QQ", ds64_chunk, 8, total_size - 8, ds64_data_size)
        all_chunks[ds64_idx] = bytes(ds64_chunk)
        body_bytes = b"WAVE" + b"".join(all_chunks)
        out = b"RF64\xff\xff\xff\xff" + body_bytes
    else:
        out = magic + struct.pack("<I", len(body_bytes)) + body_bytes
    dst_wav.write_bytes(out)


def build_rifx_from_pcm_s16be(raw_pcm_be: bytes, sample_rate: int, channels: int, extra_chunks: List[bytes]) -> bytes:
    block_align = channels * 2
    byte_rate = sample_rate * block_align
    fmt_body = struct.pack(">HHIIHH", 1, channels, sample_rate, byte_rate, block_align, 16)
    fmt_chunk = b"fmt " + struct.pack(">I", len(fmt_body)) + fmt_body
    pad = b"\x00" if len(raw_pcm_be) % 2 else b""
    data_chunk = b"data" + struct.pack(">I", len(raw_pcm_be)) + raw_pcm_be + pad
    body = b"WAVE" + fmt_chunk + data_chunk + b"".join(extra_chunks)
    return b"RIFX" + struct.pack(">I", len(body)) + body


def build_aiff_chunks_and_id3(src_aif: Path, dst_aif: Path, spec: TrackSpec, ext: Dict[str, str], id3_bytes: bytes, aifc: bool = False) -> None:
    """Enhances FFmpeg-produced AIFF with standard AIFF text chunks, ID3 chunk, and optional AIFC header."""
    raw = src_aif.read_bytes()
    assert raw[:4] == b"FORM" and raw[8:12] == b"AIFF"
    pos = 12
    comm_body = None
    ssnd_chunk = None
    while pos + 8 <= len(raw):
        cid = raw[pos : pos + 4]
        csize = struct.unpack_from(">I", raw, pos + 4)[0]
        body = raw[pos + 8 : pos + 8 + csize]
        if cid == b"COMM":
            comm_body = body
        elif cid == b"SSND":
            pad = b"\x00" if len(body) % 2 else b""
            ssnd_chunk = b"SSND" + struct.pack(">I", len(body)) + body + pad
        pos += 8 + ((csize + 1) & ~1)

    assert comm_body is not None and ssnd_chunk is not None
    chunks = []
    form_type = b"AIFF"
    if aifc:
        form_type = b"AIFC"
        fver_body = struct.pack(">I", 0xA2805140)
        chunks.append(b"FVER" + struct.pack(">I", 4) + fver_body)
        # Standard AIFF-C COMM appends compressionType 'NONE' + Pascal string
        pstr = b"\x0cnot compress"  # length 12 + 12 bytes = 13 bytes
        aifc_comm = comm_body[:18] + b"NONE" + pstr + b"\x00"  # even pad
        chunks.append(b"COMM" + struct.pack(">I", len(aifc_comm)) + aifc_comm)
    else:
        chunks.append(b"COMM" + struct.pack(">I", len(comm_body)) + comm_body)

    for cid, text in (
        (b"NAME", spec.title),
        (b"AUTH", spec.artist),
        (b"(c) ", ext["COPYRIGHT"]),
        (b"ANNO", f"{spec.album} | {spec.genre} | {spec.out_rel}"),
    ):
        tb = text.encode("utf-8")
        pad = b"\x00" if len(tb) % 2 else b""
        chunks.append(cid + struct.pack(">I", len(tb)) + tb + pad)

    chunks.append(ssnd_chunk)
    id3_pad = b"\x00" if len(id3_bytes) % 2 else b""
    chunks.append(b"ID3 " + struct.pack(">I", len(id3_bytes)) + id3_bytes + id3_pad)

    form_body = form_type + b"".join(chunks)
    dst_aif.write_bytes(b"FORM" + struct.pack(">I", len(form_body)) + form_body)


def append_w64_metadata(w64_path: Path, info_payload: bytes, id3_bytes: bytes) -> None:
    """Appends 8-byte aligned GUID chunks ('list' INFO and 'id3 ') to a Wave64 file."""
    data = bytearray(w64_path.read_bytes())
    # Ensure existing file aligns on 8 bytes
    if len(data) % 8:
        data.extend(b"\x00" * (8 - (len(data) % 8)))

    def make_w64_chunk(prefix: bytes, tail: bytes, payload: bytes) -> bytes:
        chunk_size = 24 + len(payload)
        pad_len = (8 - (chunk_size % 8)) % 8
        return prefix + tail + struct.pack("<Q", chunk_size) + payload + (b"\x00" * pad_len)

    # list chunk starts with b"INFO" payload already from build_riff_info_chunk[8:]
    info_body = info_payload[8:]  # skip LIST + 4B le size
    data.extend(make_w64_chunk(b"list", W64_GUID_TAIL_STD, info_body))
    data.extend(make_w64_chunk(b"id3 ", W64_GUID_TAIL_STD, id3_bytes))
    # Update total riff file size at offset 16 (u64 LE)
    struct.pack_into("<Q", data, 16, len(data))
    w64_path.write_bytes(bytes(data))


def build_caf_info_chunk(spec: TrackSpec, ext: Dict[str, str]) -> bytes:
    """Builds standard Apple CAF 'info' chunk payload (u32 numEntries + key\\0val\\0 pairs)."""
    pairs = [
        ("title", spec.title),
        ("artist", spec.artist),
        ("album", spec.album),
        ("genre", spec.genre),
        ("year", str(spec.year)),
        ("track number", f"{spec.idx}/{len(TRACKS)}"),
        ("composer", ext["COMPOSER"]),
        ("comments", f"Copyright-free CAF fixture {spec.out_rel}"),
        ("copyright", ext["COPYRIGHT"]),
        ("encoded by", ext["ENCODEDBY"]),
        ("tempo", str(spec.bpm)),
        ("key signature", spec.key),
    ]
    buf = bytearray(struct.pack(">I", len(pairs)))
    for k, v in pairs:
        buf.extend(k.encode("utf-8") + b"\x00" + v.encode("utf-8") + b"\x00")
    return b"info" + struct.pack(">q", len(buf)) + bytes(buf)


def insert_caf_info_chunk(caf_path: Path, info_chunk: bytes) -> None:
    """Inserts 'info' chunk right before 'data' in an Apple CAF file."""
    raw = caf_path.read_bytes()
    assert raw[:4] == b"caff"
    pos = 8
    while pos + 12 <= len(raw):
        ctype = raw[pos : pos + 4]
        csize = struct.unpack_from(">q", raw, pos + 4)[0]
        if ctype == b"data":
            caf_path.write_bytes(raw[:pos] + info_chunk + raw[pos:])
            return
        if csize < 0:
            break
        pos += 12 + csize


def write_mkv_xml_and_apply(
    target_path: Path,
    spec: TrackSpec,
    ext: Dict[str, str],
    rg_gain: str,
    rg_peak: str,
    covers: Dict[str, Path],
    duration_ms: int,
    tmp_dir: Path,
    webm_mode: bool = False,
    attach_front_before_cluster: bool = False,
) -> None:
    tags_xml = tmp_dir / f"{spec.idx}_tags.xml"
    chaps_xml = tmp_dir / f"{spec.idx}_chapters.xml"

    simple_tags = [
        ("TITLE", spec.title),
        ("ARTIST", spec.artist),
        ("ALBUM", spec.album),
        ("ALBUM_ARTIST", "Chomusuke Ensemble"),
        ("GENRE", spec.genre),
        ("DATE_RECORDED", ext["DATE"]),
        ("PART_NUMBER", f"{spec.idx}/{len(TRACKS)}"),
        ("BPM", str(spec.bpm)),
        ("COMMENT", f"Fixture {spec.out_rel}"),
        ("LYRICS", spec.lyrics),
        ("COMPOSER", ext["COMPOSER"]),
        ("PUBLISHER", ext["PUBLISHER"]),
        ("COPYRIGHT", ext["COPYRIGHT"]),
        ("ISRC", ext["ISRC"]),
        ("ENCODER", ext["ENCODER"]),
        ("REPLAYGAIN_TRACK_GAIN", rg_gain),
        ("REPLAYGAIN_TRACK_PEAK", rg_peak),
        ("MUSICBRAINZ_TRACKID", ext["MUSICBRAINZ_TRACKID"]),
        ("MOOD", ext["MOOD"]),
        ("INITIAL_KEY", ext["INITIALKEY"]),
    ]

    fmt_ns = lambda ms: f"{ms // 3600000:02d}:{(ms % 3600000) // 60000:02d}:{(ms % 60000) / 1000.0:06.3f}000000"
    simple_tags.append(("DURATION", fmt_ns(duration_ms)))

    xml_escape = lambda s: (
        s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    )
    lines = ['<?xml version="1.0" encoding="UTF-8"?>', "<Tags>", "  <Tag>", "    <Targets><TargetTypeValue>30</TargetTypeValue></Targets>"]
    for k, v in simple_tags:
        lines.append(f"    <Simple><Name>{k}</Name><String>{xml_escape(v)}</String></Simple>")
    lines.extend(["  </Tag>", "</Tags>"])
    tags_xml.write_text("\n".join(lines), encoding="utf-8")

    c1 = max(2500, duration_ms // 3)
    c2 = max(c1 + 2500, (duration_ms * 2) // 3)
    ch_lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        "<Chapters><EditionEntry>",
        "  <EditionUID>1</EditionUID>",
        f"  <ChapterAtom><ChapterUID>1</ChapterUID><ChapterTimeStart>00:00:00.000000000</ChapterTimeStart><ChapterTimeEnd>{fmt_ns(c1)}</ChapterTimeEnd><ChapterDisplay><ChapterString>Intro &amp; Theme</ChapterString><ChapterLanguage>{spec.lang}</ChapterLanguage></ChapterDisplay></ChapterAtom>",
        f"  <ChapterAtom><ChapterUID>2</ChapterUID><ChapterTimeStart>{fmt_ns(c1)}</ChapterTimeStart><ChapterTimeEnd>{fmt_ns(c2)}</ChapterTimeEnd><ChapterDisplay><ChapterString>Main Section</ChapterString><ChapterLanguage>{spec.lang}</ChapterLanguage></ChapterDisplay></ChapterAtom>",
        f"  <ChapterAtom><ChapterUID>3</ChapterUID><ChapterTimeStart>{fmt_ns(c2)}</ChapterTimeStart><ChapterTimeEnd>{fmt_ns(duration_ms)}</ChapterTimeEnd><ChapterDisplay><ChapterString>Outro Fade</ChapterString><ChapterLanguage>{spec.lang}</ChapterLanguage></ChapterDisplay></ChapterAtom>",
        "</EditionEntry></Chapters>",
    ]
    chaps_xml.write_text("\n".join(ch_lines), encoding="utf-8")

    if webm_mode:
        # WebM spec disallows full Matroska EditionUID chapter trees; attach XML tags cleanly
        run(["mkvpropedit", str(target_path), "--tags", f"global:{tags_xml}"])
        return

    # Edit tags and chapters in-place on ffmpeg-muxed Matroska so Cues remain 100% Symphonia-seekable
    run(["mkvpropedit", str(target_path), "--tags", f"global:{tags_xml}", "--chapters", str(chaps_xml)])


def extract_wav(src_media: Path, dst_wav: Path, trim_sec: Optional[float], ar: int = 48000, ac: int = 2, codec: str = "pcm_s16le") -> None:
    cmd = ["ffmpeg", "-y", "-i", str(src_media), "-vn"]
    if trim_sec is not None:
        fade_out_start = max(0.5, trim_sec - 1.5)
        cmd.extend(["-af", f"afade=t=in:st=0:d=0.05,afade=t=out:st={fade_out_start:.2f}:d=1.5", "-t", f"{trim_sec:.2f}"])
    cmd.extend(["-ar", str(ar), "-ac", str(ac), "-c:a", codec, str(dst_wav)])
    run(cmd)


def generate_tripartite_fixtures(out_dir: Path, tmp_dir: Path) -> None:
    """Builds the 6 buffer/streaming edge-case fixtures strictly from generated CC0 tracks."""
    tri_dir = out_dir / "tripartite"
    tri_dir.mkdir(parents=True, exist_ok=True)

    mono_mp3 = out_dir / "03_Before_The_Dawn_cbr_noxing.mp3"
    base_flac = out_dir / "04_Belaya_Tishina.flac"
    base_aac_m4a = out_dir / "06_Calculated_Motion_aac.m4a"
    base_wav24_mono = out_dir / "08_Firelight_Promise_24bit_mono.wav"

    # Build a synthetic > 360 KB RGB PNG cover cleanly via Pillow noise + track 03 art
    c03_jpg = next((out_dir / "covers").glob("03_*_front.jpg"))
    big_cover_bytes = None
    im = Image.open(c03_jpg).convert("RGB").resize((1024, 1024), Image.Resampling.LANCZOS)
    # Slightly subtle RGB noise guarantees PNG > 380 KB so header > 350 KB threshold
    px = im.load()
    rng = random.Random(2026)
    for y in range(0, 1024, 2):
        for x in range(0, 1024, 2):
            r, g, b = px[x, y]
            px[x, y] = (r ^ (rng.getrandbits(2)), g ^ (rng.getrandbits(2)), b ^ (rng.getrandbits(2)))
    buf = io.BytesIO()
    im.save(buf, format="PNG", compress_level=1)
    big_cover_bytes = buf.getvalue()
    assert len(big_cover_bytes) > 360_000, f"Big cover unexpectedly small: {len(big_cover_bytes)}"

    # Strip ID3/APEv2/ID3v1 from 03_Before_The_Dawn_cbr_noxing.mp3 to isolate raw CBR MP3 frames
    raw_mp3_data = mono_mp3.read_bytes()
    start = 0
    if raw_mp3_data.startswith(b"ID3"):
        sz = ((raw_mp3_data[6] & 0x7F) << 21) | ((raw_mp3_data[7] & 0x7F) << 14) | ((raw_mp3_data[8] & 0x7F) << 7) | (raw_mp3_data[9] & 0x7F)
        start = 10 + sz
    end = len(raw_mp3_data)
    if end >= 128 and raw_mp3_data[end - 128 : end - 125] == b"TAG":
        end -= 128
    ape_pos = raw_mp3_data.rfind(b"APETAGEX", 0, end)
    if ape_pos != -1:
        end = ape_pos
    pure_cbr_frames = raw_mp3_data[start:end]

    # Helpers to craft ID3v2.3 frames cleanly
    synchsafe = lambda v: bytes([(v >> 21) & 0x7F, (v >> 14) & 0x7F, (v >> 7) & 0x7F, v & 0x7F])

    # 1. giant_cover.mp3 (> 360 KB ID3v2 APIC)
    apic_payload = b"\x00image/png\x00\x03GiantCover\x00" + big_cover_bytes
    apic_frame = b"APIC" + struct.pack(">I", len(apic_payload)) + b"\x00\x00" + apic_payload
    id3_hdr = b"ID3\x03\x00\x00" + synchsafe(len(apic_frame))
    (tri_dir / "giant_cover.mp3").write_bytes(id3_hdr + apic_frame + pure_cbr_frames)

    # 2. giant_cover.flac (compact 15s FLAC with >360 KB PICTURE block)
    flac_15_tmp = tmp_dir / "tri_giant.flac"
    run(["ffmpeg", "-y", "-i", str(base_flac), "-t", "15", "-c:a", "flac", str(flac_15_tmp)])
    f = FLAC(flac_15_tmp)
    f.clear_pictures()
    pic = Picture()
    pic.type = 3
    pic.mime = "image/png"
    pic.desc = "Giant 1024x1024 Cover"
    pic.width = 1024
    pic.height = 1024
    pic.depth = 24
    pic.data = big_cover_bytes
    f.add_picture(pic)
    f["TITLE"] = "Giant Cover FLAC Fixture"
    f.save()
    shutil.move(flac_15_tmp, tri_dir / "giant_cover.flac")

    # 3. eof_chirp.mp3 (raw CBR frames + APEv2 + ID3v1 with fake 0xFF 0xFB syncwords)
    fake_sync = b"\xff\xfb\x90\x00" + b"X" * 20
    ape_item = struct.pack("<II", len(fake_sync), 0) + b"COMMENT\x00" + fake_sync
    ape_hdr = b"APETAGEX" + struct.pack("<IIII", 2000, 32 + len(ape_item), 1, 1 << 31 | 1 << 29) + b"\x00" * 8
    ape_ftr = b"APETAGEX" + struct.pack("<IIII", 2000, 32 + len(ape_item), 1, 1 << 31) + b"\x00" * 8
    id3v1 = bytearray(b"TAG" + b"\x00" * 125)
    id3v1[3:33] = (b"Fake Title " + fake_sync)[:30].ljust(30, b"\x00")
    id3v1[97:127] = (b"Chirp " + fake_sync)[:30].ljust(30, b"\x00")
    (tri_dir / "eof_chirp.mp3").write_bytes(pure_cbr_frames + ape_hdr + ape_item + ape_ftr + bytes(id3v1))

    # 4. non_faststart.m4a (M4A with moov atom at EOF after mdat)
    run([
        "ffmpeg", "-y", "-i", str(base_aac_m4a), "-t", "20", "-vn", "-c:a", "copy",
        "-f", "mp4", str(tri_dir / "non_faststart.m4a")
    ])

    # 5. trailing_chunks.wav (WAV with trailing LIST/INFO after data)
    wav_raw = base_wav24_mono.read_bytes()
    # Extract clean RIFF + fmt + data only (up to end of data) then append trailing LIST/INFO
    fmt_idx = wav_raw.index(b"fmt ")
    fmt_sz = struct.unpack_from("<I", wav_raw, fmt_idx + 4)[0]
    fmt_chunk = wav_raw[fmt_idx : fmt_idx + 8 + ((fmt_sz + 1) & ~1)]
    data_idx = wav_raw.index(b"data")
    data_sz = struct.unpack_from("<I", wav_raw, data_idx + 4)[0]
    data_chunk = wav_raw[data_idx : data_idx + 8 + ((data_sz + 1) & ~1)]
    info_body = b"INFOINAM\x16\x00\x00\x00Trailing Chunk Artist\x00"
    if len(info_body) % 2:
        info_body += b"\x00"
    trailing_list = b"LIST" + struct.pack("<I", len(info_body)) + info_body
    body = b"WAVE" + fmt_chunk + data_chunk + trailing_list
    (tri_dir / "trailing_chunks.wav").write_bytes(b"RIFF" + struct.pack("<I", len(body)) + body)

    # 6. head_3mb_tail_25kb.mp3 (ID3v2 > 3 MB + pure CBR frames + APEv2/ID3v1 ~25 KB tail)
    padding_payload = b"PRIV_PAD\x00" + b"M" * (3_150_000)
    priv_frame = b"PRIV" + struct.pack(">I", len(padding_payload)) + b"\x00\x00" + padding_payload
    head_tag = b"ID3\x03\x00\x00" + synchsafe(len(priv_frame)) + priv_frame
    tail_val = b"\xff\xfb\x90\x00" + b"T" * 24_900
    tail_item = struct.pack("<II", len(tail_val), 0) + b"COMMENT\x00" + tail_val
    tail_hdr = b"APETAGEX" + struct.pack("<IIII", 2000, 32 + len(tail_item), 1, 1 << 31 | 1 << 29) + b"\x00" * 8
    tail_ftr = b"APETAGEX" + struct.pack("<IIII", 2000, 32 + len(tail_item), 1, 1 << 31) + b"\x00" * 8
    (tri_dir / "head_3mb_tail_25kb.mp3").write_bytes(
        head_tag + pure_cbr_frames + tail_hdr + tail_item + tail_ftr + bytes(id3v1)
    )


def generate_benchmark_library(source_dir: Path, out_dir: Path) -> None:
    """Builds 50 tiny (~3.5s) deterministic files in library/{opus,m4a,mp3,wav,flac} for benchmark_test.rs."""
    lib_dir = out_dir / "library"
    formats = {
        "opus": ("libopus", ["-b:a", "96k"], "opus"),
        "m4a": ("aac", ["-b:a", "160k", "-movflags", "+faststart"], "mp4"),
        "mp3": ("libmp3lame", ["-q:a", "4"], "mp3"),
        "wav": ("pcm_s16le", [], "wav"),
        "flac": ("flac", [], "flac"),
    }
    for subdir in formats:
        (lib_dir / subdir).mkdir(parents=True, exist_ok=True)

    # First 10 tracks produce distinct real audio snippets per format
    for i in range(1, 11):
        spec = TRACKS[i - 1]
        src_mp4 = source_dir / f"{spec.src_base}.mp4"
        for subdir, (codec, extra_args, muxer) in formats.items():
            dst = lib_dir / subdir / f"sample_{i:02d}.{subdir}"
            cmd = [
                "ffmpeg", "-y", "-i", str(src_mp4), "-vn", "-t", "3.5",
                "-af", "afade=t=in:st=0:d=0.05,afade=t=out:st=3.0:d=0.5",
                "-ar", "48000", "-ac", "2", "-c:a", codec,
                *extra_args,
            ]
            if muxer == "mp4":
                cmd.extend(["-f", "mp4"])
            cmd.append(str(dst))
            run(cmd)


def main() -> None:
    parser = argparse.ArgumentParser(description="Build copyright-free audio assets submodule")
    parser.add_argument("--source-dir", type=Path, default=DEFAULT_SOURCE_DIR)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    parser.add_argument("--mac-bin", type=Path, default=MAC_BIN_DEFAULT)
    parser.add_argument("--sox-bin", type=str, default=SOX_NG_DEFAULT, help="Path or executable name for sox_ng (used for DSD64 .dsf/.dff encoding)")
    parser.add_argument("--dsd-gain", type=float, default=-6.0, help="Pre-SDM gain in dB passed to sox_ng (default: -6.0)")
    parser.add_argument("--keep-existing-covers", action="store_true", help="Reuse existing files in covers/ when all 4 variants already exist")
    parser.add_argument("--only-track", type=int, nargs="+", default=None, help="Only build specified track index(es) (e.g. 29 30) and skip auxiliary fixtures")
    parser.add_argument("--only-aux", action="store_true", help="Only regenerate tripartite and library fixtures")
    args = parser.parse_args()

    src_dir: Path = args.source_dir
    out_dir: Path = args.out_dir
    covers_dir = out_dir / "covers"
    hls_dir = out_dir / "hls"
    covers_dir.mkdir(parents=True, exist_ok=True)
    hls_dir.mkdir(parents=True, exist_ok=True)

    selected_tracks = (
        [t for t in TRACKS if t.idx in set(args.only_track)]
        if args.only_track is not None
        else TRACKS
    )
    if not args.only_aux and not selected_tracks:
        sys.exit(f"No track found matching index(es) {args.only_track}")

    if not args.only_aux:
        if any(t.kind == "ape" for t in selected_tracks) and not args.mac_bin.is_file():
            sys.exit(f"Monkey's Audio CLI missing at {args.mac_bin}")
        if any(t.kind in ("dsf", "dff") for t in selected_tracks):
            if not (shutil.which(args.sox_bin) or Path(args.sox_bin).is_file()):
                sys.exit(f"sox_ng binary missing: {args.sox_bin}")

    with tempfile.TemporaryDirectory(prefix="map_assets_") as td:
        tmp_dir = Path(td)
        summary = []

        if args.only_aux:
            print("\nGenerating tripartite edge-case fixtures...")
            generate_tripartite_fixtures(out_dir, tmp_dir)
            print("Generating library benchmark fixtures (50 clips)...")
            generate_benchmark_library(src_dir, out_dir)
            print("\nDone building auxiliary assets!")
            return

        for spec in selected_tracks:
            src_mp4 = src_dir / f"{spec.src_base}.mp4"
            if not src_mp4.is_file():
                sys.exit(f"Missing source track: {src_mp4}")

            out_path = out_dir / spec.out_rel
            out_path.parent.mkdir(parents=True, exist_ok=True)
            slug = f"{spec.idx:02d}_{spec.src_base}"
            existing_covers = {
                "front_full": covers_dir / f"{slug}_front.jpg",
                "front": covers_dir / f"{slug}_front.jpg",
                "back": covers_dir / f"{slug}_back.png",
                "icon32": covers_dir / f"{slug}_icon32.png",
                "leaflet": covers_dir / f"{slug}_leaflet.webp",
            }
            if args.keep_existing_covers and all(
                existing_covers[key].is_file() for key in ("front", "back", "icon32", "leaflet")
            ):
                covers = existing_covers
            else:
                covers = extract_and_generate_covers(spec, src_mp4, covers_dir, tmp_dir)

            # Prepare intermediate normalized WAV keeping original song duration untouched
            ar = 44100 if spec.kind in ("mp3_cbr_mono_noxing", "wav_24_stereo", "ape", "dsf", "dff") else 48000
            ac = 1 if spec.kind in ("mp3_cbr_mono_noxing", "wav_24_mono", "dsf", "dff") else 2
            tmp_wav = tmp_dir / f"{spec.idx:02d}_norm.wav"
            extract_wav(src_mp4, tmp_wav, spec.trim_sec, ar=ar, ac=ac, codec="pcm_s16le")

            rg_gain, rg_peak = measure_replaygain(tmp_wav)
            dur_probe = json.loads(
                run(["ffprobe", "-v", "quiet", "-show_entries", "format=duration", "-of", "json", str(tmp_wav)], capture=True).stdout
            )
            dur_ms = int(round(float(dur_probe["format"]["duration"]) * 1000))
            ext = extended_tag_values(spec, len(TRACKS))

            k = spec.kind
            if k == "mp3_vbr_max":
                run(["ffmpeg", "-y", "-i", str(tmp_wav), "-c:a", "libmp3lame", "-q:a", "2", str(out_path)])
                f = MP3(out_path, ID3=ID3)
                if f.tags is None:
                    f.add_tags()
                apply_id3_tags(f.tags, spec, ext, rg_gain, rg_peak, covers, dur_ms, full_four_pics=True)
                f.save(v2_version=4, v1=2)

            elif k == "mp3_cbr_mono_noxing":
                run(["ffmpeg", "-y", "-i", str(tmp_wav), "-c:a", "libmp3lame", "-b:a", "128k", "-write_xing", "0", str(out_path)])
                f = MP3(out_path, ID3=ID3)
                if f.tags is None:
                    f.add_tags()
                apply_id3_tags(f.tags, spec, ext, rg_gain, rg_peak, covers, dur_ms, full_four_pics=False)
                f.save(v2_version=4, v1=2)

            elif k == "mp2":
                run(["ffmpeg", "-y", "-i", str(tmp_wav), "-c:a", "libtwolame", "-b:a", "192k", str(out_path)])
                raw_mp2 = out_path.read_bytes()
                tag_bytes = build_raw_id3_bytes(spec, ext, rg_gain, rg_peak, covers, dur_ms, v2_version=4, full_four_pics=False)
                out_path.write_bytes(tag_bytes + raw_mp2)

            elif k == "opus":
                run(["ffmpeg", "-y", "-i", str(tmp_wav), "-c:a", "libopus", "-b:a", "96k", str(out_path)])
                f = OggOpus(out_path)
                for tk, tv in build_vorbis_dict(spec, ext, rg_gain, rg_peak, dur_ms).items():
                    f[tk] = tv
                pics = [
                    make_flac_picture(covers["front"], 3, "image/jpeg", "Front Cover"),
                    make_flac_picture(covers["back"], 4, "image/png", "Back Cover"),
                ]
                f["METADATA_BLOCK_PICTURE"] = [base64.b64encode(p.write()).decode("ascii") for p in pics]
                f.save()

            elif k in ("ogg_vorbis", "oga_vorbis"):
                run(["ffmpeg", "-y", "-i", str(tmp_wav), "-f", "ogg", "-c:a", "libvorbis", "-q:a", "4", str(out_path)])
                f = OggVorbis(out_path)
                for tk, tv in build_vorbis_dict(spec, ext, rg_gain, rg_peak, dur_ms).items():
                    f[tk] = tv
                pics = [
                    make_flac_picture(covers["front"], 3, "image/jpeg", "Front Cover"),
                    make_flac_picture(covers["back"], 4, "image/png", "Back Cover"),
                ]
                f["METADATA_BLOCK_PICTURE"] = [base64.b64encode(p.write()).decode("ascii") for p in pics]
                f.save()

            elif k == "flac_24":
                tmp_wav24 = tmp_dir / "04_24bit.wav"
                extract_wav(src_mp4, tmp_wav24, spec.trim_sec, ar=48000, ac=2, codec="pcm_s24le")
                run(["ffmpeg", "-y", "-i", str(tmp_wav24), "-c:a", "flac", "-sample_fmt", "s32", str(out_path)])
                f = FLAC(out_path)
                for tk, tv in build_vorbis_dict(spec, ext, rg_gain, rg_peak, dur_ms).items():
                    f[tk] = tv
                f.clear_pictures()
                f.add_picture(make_flac_picture(covers["front"], 3, "image/jpeg", "Front Cover"))
                f.add_picture(make_flac_picture(covers["back"], 4, "image/png", "Back Cover"))
                f.add_picture(make_flac_picture(covers["leaflet"], 5, "image/webp", "Leaflet WebP"))
                # Add non-CDDA 48kHz binary CUESHEET block (lead_in=0, is_compact_disc=0x00)
                cs_cat = ext["BARCODE"].encode("ascii")[:128].ljust(13, b"0")
                cs_isrc = ext["ISRC"].encode("ascii")[:12]
                total_samples = int((dur_ms / 1000.0) * 48000)
                cs_buf = bytearray(struct.pack(">128sQB258xB", cs_cat, 0, 0x00, 2))
                cs_buf.extend(struct.pack(">QB12sB13xB", 0, 1, cs_isrc, 0, 1))
                cs_buf.extend(struct.pack(">QB3x", 1, 0))
                cs_buf.extend(struct.pack(">QB12sB13xB", total_samples, 170, b"", 0, 0))
                f.cuesheet = CueSheet(io.BytesIO(cs_buf))
                f.save()

            elif k in ("m4a_aac", "m4a_alac"):
                # Generate FFmpeg metadata + chapters file first so faststart puts moov at head
                ffmeta = tmp_dir / f"{spec.idx}_ffmeta.txt"
                c1 = max(2500, dur_ms // 3)
                c2 = max(c1 + 2500, (dur_ms * 2) // 3)
                ffmeta.write_text(
                    ";FFMETADATA1\n"
                    "[CHAPTER]\nTIMEBASE=1/1000\nSTART=0\nEND=" + str(c1) + "\ntitle=Intro & Theme\n"
                    "[CHAPTER]\nTIMEBASE=1/1000\nSTART=" + str(c1) + "\nEND=" + str(c2) + "\ntitle=Main Section\n"
                    "[CHAPTER]\nTIMEBASE=1/1000\nSTART=" + str(c2) + "\nEND=" + str(dur_ms) + "\ntitle=Outro\n",
                    encoding="utf-8",
                )
                codec_args = ["-c:a", "alac"] if k == "m4a_alac" else ["-c:a", "aac", "-b:a", "192k"]
                run(["ffmpeg", "-y", "-i", str(tmp_wav), "-i", str(ffmeta), "-map_metadata", "1", "-f", "mp4", *codec_args, "-movflags", "+faststart", str(out_path)])
                f = MP4(out_path)
                f["\xa9nam"] = [spec.title]
                f["\xa9ART"] = [spec.artist]
                f["\xa9alb"] = [spec.album]
                f["aART"] = ["Chomusuke Ensemble"]
                f["\xa9gen"] = [spec.genre]
                f["\xa9day"] = [ext["DATE"]]
                f["trkn"] = [(spec.idx, len(TRACKS))]
                f["disk"] = [(1, 2)]
                f["\xa9lyr"] = [spec.lyrics]
                f["\xa9cmt"] = [f"Fixture {spec.out_rel} (CC0)"]
                f["tmpo"] = [spec.bpm]
                f["\xa9wrt"] = [ext["WRITER"]]
                f["\xa9too"] = [ext["ENCODER"]]
                f["cprt"] = [ext["COPYRIGHT"]]
                f["\xa9grp"] = [ext["GROUPING"]]
                f["desc"] = [ext["TDES"]]
                f["catg"] = [ext["TCAT"]]
                f["purl"] = [ext["WFED"]]
                f["egid"] = [ext["TGID"]]
                f["keyw"] = [ext["TKWD"]]
                f["rtng"] = [0]
                for fk, fv in {
                    "ISRC": ext["ISRC"],
                    "BARCODE": ext["BARCODE"],
                    "CATALOGNUMBER": ext["CATALOGNUMBER"],
                    "MusicBrainz Track Id": ext["MUSICBRAINZ_TRACKID"],
                    "REPLAYGAIN_TRACK_GAIN": rg_gain,
                    "REPLAYGAIN_TRACK_PEAK": rg_peak,
                    "CONDUCTOR": ext["CONDUCTOR"],
                    "PRODUCER": ext["PRODUCER"],
                    "LABEL": ext["LABEL"],
                    "MOOD": ext["MOOD"],
                    "INITIALKEY": ext["INITIALKEY"],
                    "STUDIO_ENGINE": "miniaudio_player",
                }.items():
                    f[f"----:com.apple.iTunes:{fk}"] = [MP4FreeForm(fv.encode("utf-8"))]
                covs = [MP4Cover(covers["front"].read_bytes(), imageformat=MP4Cover.FORMAT_JPEG)]
                if k == "m4a_aac":
                    covs.append(MP4Cover(covers["back"].read_bytes(), imageformat=MP4Cover.FORMAT_PNG))
                f["covr"] = covs
                f.save()

            elif k == "wavpack":
                run(["ffmpeg", "-y", "-i", str(tmp_wav), "-c:a", "wavpack", str(out_path)])
                f = WavPack(out_path)
                if f.tags is None:
                    f.add_tags()
                for tk, tv in build_vorbis_dict(spec, ext, rg_gain, rg_peak, dur_ms).items():
                    f[tk] = tv
                f["Year"] = str(spec.year)
                f["Track"] = f"{spec.idx}/{len(TRACKS)}"
                f["Disc"] = "1/2"
                f["Cover Art (Front)"] = APEValue(b"cover.jpg\x00" + covers["front"].read_bytes(), APE_BINARY)
                f["Cover Art (Back)"] = APEValue(b"cover_back.png\x00" + covers["back"].read_bytes(), APE_BINARY)
                f.save()

            elif k == "ape":
                run([str(args.mac_bin), str(tmp_wav), str(out_path), "-c2000"])
                tag = APEv2()
                for tk, tv in build_vorbis_dict(spec, ext, rg_gain, rg_peak, dur_ms).items():
                    tag[tk] = tv
                tag["Year"] = str(spec.year)
                tag["Track"] = f"{spec.idx}/{len(TRACKS)}"
                tag["Disc"] = "1/2"
                tag["Cover Art (Front)"] = APEValue(b"cover.jpg\x00" + covers["front"].read_bytes(), APE_BINARY)
                tag["Cover Art (Back)"] = APEValue(b"cover_back.png\x00" + covers["back"].read_bytes(), APE_BINARY)
                tag.save(out_path)

            elif k == "adts_aac_id3":
                run(["ffmpeg", "-y", "-i", str(tmp_wav), "-f", "adts", "-c:a", "aac", "-b:a", "192k", str(out_path)])
                adts_raw = out_path.read_bytes()
                # Compact ID3v2.3 tag (< 3.8 KB total with 32x32 PNG icon) so ADTS sync frame falls inside initial 4096-byte probe!
                tag_bytes = build_raw_id3_bytes(spec, ext, rg_gain, rg_peak, covers, dur_ms, v2_version=3, compact_pic_only=True)
                out_path.write_bytes(tag_bytes + adts_raw)

            elif k == "mka_flac":
                run([
                    "ffmpeg", "-y", "-i", str(tmp_wav), "-c:a", "flac",
                    "-attach", str(covers["front"]), "-metadata:s:1", "mimetype=image/jpeg", "-metadata:s:1", "filename=cover.jpg",
                    "-attach", str(covers["back"]), "-metadata:s:2", "mimetype=image/png", "-metadata:s:2", "filename=cover_back.png",
                    str(out_path),
                ])
                write_mkv_xml_and_apply(out_path, spec, ext, rg_gain, rg_peak, covers, dur_ms, tmp_dir, webm_mode=False)

            elif k == "webm_opus":
                run(["ffmpeg", "-y", "-i", str(tmp_wav), "-c:a", "libopus", "-b:a", "96k", str(out_path)])
                write_mkv_xml_and_apply(out_path, spec, ext, rg_gain, rg_peak, covers, dur_ms, tmp_dir, webm_mode=True)

            elif k == "mkv_av":
                run([
                    "ffmpeg", "-y", "-i", str(src_mp4), "-sn",
                    "-vf", "scale=512:512", "-r", "1", "-g", "300", "-c:v", "libx264", "-preset", "veryfast", "-crf", "34", "-pix_fmt", "yuv420p",
                    "-ar", "48000", "-ac", "2", "-c:a", "libopus", "-b:a", "96k",
                    "-attach", str(covers["front_full"]), "-metadata:s:2", "mimetype=image/jpeg", "-metadata:s:2", "filename=cover.jpg",
                    "-shortest", str(out_path),
                ])
                mkv_dur = int(round(float(json.loads(run(["ffprobe", "-v", "quiet", "-show_entries", "format=duration", "-of", "json", str(out_path)], capture=True).stdout)["format"]["duration"]) * 1000))
                write_mkv_xml_and_apply(out_path, spec, ext, rg_gain, rg_peak, covers, mkv_dur, tmp_dir, webm_mode=False)

            elif k in ("wav_24_mono", "wav_24_stereo", "wav_16_stereo", "bwf", "rf64"):
                codec = "pcm_s24le" if "24" in k else "pcm_s16le"
                raw_wav = tmp_dir / f"{spec.idx:02d}_pcm.wav"
                extract_wav(src_mp4, raw_wav, spec.trim_sec, ar=ar, ac=ac, codec=codec)
                if k == "rf64":
                    rf_tmp = tmp_dir / f"{spec.idx:02d}_rf64_base.wav"
                    run(["ffmpeg", "-y", "-i", str(raw_wav), "-c:a", "copy", "-rf64", "always", str(rf_tmp)])
                    raw_wav = rf_tmp
                info_chunk = build_riff_info_chunk(spec, ext, big_endian=False)
                id3_raw = build_raw_id3_bytes(spec, ext, rg_gain, rg_peak, covers, dur_ms, v2_version=4)
                id3_pad = b"\x00" if len(id3_raw) % 2 else b""
                id3_chunk = b"ID3 " + struct.pack("<I", len(id3_raw)) + id3_raw + id3_pad
                extras = [build_bext_chunk(spec, ext), info_chunk, id3_chunk] if k in ("bwf", "rf64") else [info_chunk, id3_chunk]
                rebuild_riff_with_chunks(raw_wav, out_path, extras, rf64=(k == "rf64"))

            elif k == "rifx":
                raw_be = tmp_dir / f"{spec.idx:02d}.s16be"
                cmd = ["ffmpeg", "-y", "-i", str(src_mp4), "-vn"]
                if spec.trim_sec is not None:
                    cmd.extend(["-t", f"{spec.trim_sec:.2f}", "-af", f"afade=t=in:st=0:d=0.05,afade=t=out:st={max(0.5, spec.trim_sec - 1.5):.2f}:d=1.5"])
                cmd.extend(["-ar", "48000", "-ac", "2", "-f", "s16be", "-c:a", "pcm_s16be", str(raw_be)])
                run(cmd)
                info_chunk = build_riff_info_chunk(spec, ext, big_endian=True)
                id3_raw = build_raw_id3_bytes(spec, ext, rg_gain, rg_peak, covers, dur_ms, v2_version=4)
                id3_pad = b"\x00" if len(id3_raw) % 2 else b""
                id3_chunk = b"ID3 " + struct.pack(">I", len(id3_raw)) + id3_raw + id3_pad
                out_path.write_bytes(build_rifx_from_pcm_s16be(raw_be.read_bytes(), 48000, 2, [info_chunk, id3_chunk]))

            elif k == "w64":
                run(["ffmpeg", "-y", "-i", str(tmp_wav), "-f", "w64", "-c:a", "pcm_s16le", str(out_path)])
                info_chunk = build_riff_info_chunk(spec, ext, big_endian=False)
                id3_raw = build_raw_id3_bytes(spec, ext, rg_gain, rg_peak, covers, dur_ms, v2_version=4)
                append_w64_metadata(out_path, info_chunk, id3_raw)

            elif k in ("aif", "aiff", "aifc"):
                tmp_aif = tmp_dir / f"{spec.idx:02d}_base.aif"
                run(["ffmpeg", "-y", "-i", str(tmp_wav), "-f", "aiff", "-c:a", "pcm_s16be", str(tmp_aif)])
                id3_raw = build_raw_id3_bytes(spec, ext, rg_gain, rg_peak, covers, dur_ms, v2_version=4)
                build_aiff_chunks_and_id3(tmp_aif, out_path, spec, ext, id3_raw, aifc=(k == "aifc"))

            elif k == "caf":
                run(["ffmpeg", "-y", "-i", str(tmp_wav), "-f", "caf", "-c:a", "pcm_s16be", str(out_path)])
                insert_caf_info_chunk(out_path, build_caf_info_chunk(spec, ext))

            elif k == "dsf":
                tmp_wav24 = tmp_dir / f"{spec.idx:02d}_dsd_in.wav"
                extract_wav(src_mp4, tmp_wav24, spec.trim_sec, ar=44100, ac=1, codec="pcm_s24le")
                tmp_dsf_raw = tmp_dir / f"{spec.idx:02d}_raw.dsf"
                gain_str = f"{args.dsd_gain:g}"
                run([
                    args.sox_bin, str(tmp_wav24), "-b", "1", str(tmp_dsf_raw),
                    "gain", gain_str, "rate", "-v", "2822400", "sdm", "-f", "clans-5",
                ])
                id3_raw = build_raw_id3_bytes(spec, ext, rg_gain, rg_peak, covers, dur_ms, v2_version=4)
                dsf_bytes = bytearray(tmp_dsf_raw.read_bytes())
                meta_offset = len(dsf_bytes)
                dsf_bytes.extend(id3_raw)
                struct.pack_into("<QQ", dsf_bytes, 12, len(dsf_bytes), meta_offset)
                out_path.write_bytes(bytes(dsf_bytes))

            elif k == "dff":
                tmp_wav24 = tmp_dir / f"{spec.idx:02d}_dsd_in.wav"
                extract_wav(src_mp4, tmp_wav24, spec.trim_sec, ar=44100, ac=1, codec="pcm_s24le")
                tmp_dff_raw = tmp_dir / f"{spec.idx:02d}_raw.dff"
                gain_str = f"{args.dsd_gain:g}"
                run([
                    args.sox_bin, str(tmp_wav24), "-b", "1", str(tmp_dff_raw),
                    "gain", gain_str, "rate", "-v", "2822400", "sdm", "-f", "clans-5",
                ])
                dff_bytes = bytearray(tmp_dff_raw.read_bytes())
                if len(dff_bytes) & 1:
                    dff_bytes.append(0)
                artist_b = spec.artist.encode("utf-8")
                title_b = spec.title.encode("utf-8")
                diin_payload = (
                    build_dff_chunk(b"DIAR", struct.pack(">I", len(artist_b)) + artist_b)
                    + build_dff_chunk(b"DITI", struct.pack(">I", len(title_b)) + title_b)
                )
                diin_chunk = build_dff_chunk(b"DIIN", diin_payload)
                comment_b = f"Royalty-free fixture {spec.out_rel} generated for miniaudio_player".encode("utf-8")
                comt_payload = struct.pack(">HHBBBBHHI", 1, 2026, 5, 15, 12, 0, 0, 0, len(comment_b)) + comment_b
                comt_chunk = build_dff_chunk(b"COMT", comt_payload)
                id3_raw = build_raw_id3_bytes(spec, ext, rg_gain, rg_peak, covers, dur_ms, v2_version=4)
                id3_chunk = build_dff_chunk(b"ID3 ", id3_raw)
                dff_bytes.extend(diin_chunk)
                dff_bytes.extend(comt_chunk)
                dff_bytes.extend(id3_chunk)
                # Also fixes SoX_ng v14.7.0.9's doubled FRM8 form_size bug on .dff outputs.
                struct.pack_into(">Q", dff_bytes, 4, len(dff_bytes) - 12)
                out_path.write_bytes(bytes(dff_bytes))

            elif k == "hls_clear":
                run([
                    "ffmpeg", "-y", "-i", str(tmp_wav), "-c:a", "aac", "-b:a", "160k",
                    "-f", "hls", "-hls_time", "10", "-hls_list_size", "0",
                    "-hls_segment_filename", str(hls_dir / "28_seg_%d.ts"),
                    str(out_path),
                ])

            elif k == "hls_aes":
                key_file = hls_dir / "26_Where_Miracles_Start.key"
                key_file.write_bytes(bytes.fromhex("00112233445566778899aabbccddeeff"))
                keyinfo = tmp_dir / "hls_aes.keyinfo"
                keyinfo.write_text(
                    "26_Where_Miracles_Start.key\n"
                    f"{key_file}\n"
                    "0102030405060708090a0b0c0d0e0f10\n",
                    encoding="utf-8",
                )
                run([
                    "ffmpeg", "-y", "-i", str(tmp_wav), "-c:a", "aac", "-b:a", "160k",
                    "-f", "hls", "-hls_time", "10", "-hls_list_size", "0",
                    "-hls_key_info_file", str(keyinfo),
                    "-hls_segment_filename", str(hls_dir / "26_aes_%d.ts"),
                    str(out_path),
                ])

            else:
                sys.exit(f"Unknown track kind: {k}")

            size_kb = out_path.stat().st_size / 1024.0
            summary.append((spec.idx, spec.out_rel, size_kb, dur_ms / 1000.0))
            print(f"[{spec.idx:02d}/{len(TRACKS)}] {spec.out_rel:56s} {size_kb:8.1f} KB  ({dur_ms/1000.0:5.1f}s)")

        if args.only_track is not None:
            print(f"\nDone building track #{args.only_track}!")
            return

        print("\nGenerating tripartite edge-case fixtures...")
        generate_tripartite_fixtures(out_dir, tmp_dir)

        print("Generating library benchmark fixtures (50 clips)...")
        generate_benchmark_library(src_dir, out_dir)

        print("\nDone building all assets!")


if __name__ == "__main__":
    main()
