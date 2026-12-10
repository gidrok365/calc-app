"""Audio -> notes (PDF score + MIDI + short summary).

Pipeline: Spotify basic-pitch (ONNX) for note detection, librosa for tempo/key,
quantisation to an eighth-note grid, LilyPond for engraving.
"""
import collections
import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass

import librosa
import numpy as np

NAMES = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B']
FLAT_NAMES = ['C', 'Db', 'D', 'Eb', 'E', 'F', 'Gb', 'G', 'Ab', 'A', 'Bb', 'B']
LY_SHARP = ['c', 'cis', 'd', 'dis', 'e', 'f', 'fis', 'g', 'gis', 'a', 'ais', 'b']
LY_FLAT = ['c', 'des', 'd', 'ees', 'e', 'f', 'ges', 'g', 'aes', 'a', 'bes', 'b']
MAJ = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
MIN = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])
# tonic pitch classes whose key signature uses flats
FLAT_MAJ = {5, 10, 3, 8, 1}       # F Bb Eb Ab Db
FLAT_MIN = {2, 7, 0, 5, 10}       # Dm Gm Cm Fm Bbm

MAX_SECONDS = int(os.environ.get('MAX_SECONDS', '600'))


@dataclass
class Result:
    pdf: str
    midi: str
    key: str
    tempo: int
    bars: int
    seconds: float
    scale_notes: str
    workdir: str
    pages: list = None  # png previews, file names inside workdir


def _key(y, sr):
    chroma = librosa.feature.chroma_cqt(y=librosa.effects.harmonic(y), sr=sr).mean(1)
    best = max((np.corrcoef(chroma, np.roll(p, i))[0, 1], i, m)
               for i in range(12) for p, m in ((MAJ, 'maj'), (MIN, 'min')))
    _, tonic, mode = best
    flats = tonic in (FLAT_MAJ if mode == 'maj' else FLAT_MIN)
    return tonic, mode, flats, chroma


def _ly_pitch(p, flats):
    name = (LY_FLAT if flats else LY_SHARP)[p % 12]
    d = p // 12 - 4
    return name + ("'" * d if d > 0 else ',' * (-d))


def _split(k):
    out = []
    for d in (8, 6, 4, 3, 2, 1):
        while k >= d:
            out.append(d)
            k -= d
    return out


DUR = {1: '8', 2: '4', 3: '4.', 4: '2', 6: '2.', 8: '1'}


def _bar(slots, sustain, flats):
    ev = []
    for p in slots:
        if p is None and ev and (sustain or ev[-1][0] is None):
            ev[-1][1] += 1
        elif p is not None and ev and sustain and ev[-1][0] == p:
            ev[-1][1] += 1
        else:
            ev.append([p, 1])
    s = []
    for p, k in ev:
        parts = _split(k)
        for j, d in enumerate(parts):
            if p is None:
                s.append('r' + DUR[d])
            else:
                s.append(_ly_pitch(p, flats) + DUR[d] + ('~' if j < len(parts) - 1 else ''))
    return ' '.join(s)


def _esc(s):
    return s.replace('\\', '').replace('"', "'")


def transcribe(audio_path, title='Транскрипция', lilypond_bin='lilypond', outdir=None,
               progress=lambda stage: None):
    from basic_pitch import ICASSP_2022_MODEL_PATH
    from basic_pitch.inference import predict

    work = outdir or tempfile.mkdtemp(prefix='notes_')
    os.makedirs(work, exist_ok=True)
    wav = os.path.join(work, 'in.wav')
    progress('decode')
    try:
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', audio_path, '-t', str(MAX_SECONDS),
                        '-vn', '-ac', '1', '-ar', '22050', wav], check=True, timeout=300)
    except subprocess.CalledProcessError:
        raise ValueError('Не удалось прочитать аудио. Пришлите mp3, wav, m4a, ogg или flac.')
    try:
        return _run(wav, title, lilypond_bin, work, progress, predict, ICASSP_2022_MODEL_PATH)
    finally:
        if os.path.exists(wav):
            os.remove(wav)


def _run(wav, title, lilypond_bin, work, progress, predict, model):

    y, sr = librosa.load(wav, sr=22050, mono=True)
    seconds = len(y) / sr
    if seconds < 3:
        raise ValueError('Слишком короткий фрагмент (нужно хотя бы 3 секунды).')

    progress('rhythm')
    tempo, beats = librosa.beat.beat_track(y=y, sr=sr)
    tempo = float(np.atleast_1d(tempo)[0])
    bt = librosa.frames_to_time(beats, sr=sr)
    if len(bt) < 4:  # no clear pulse: fall back to a fixed grid
        step = 60.0 / (tempo or 100)
        bt = np.arange(0, seconds, step)
    tonic, mode, flats, chroma = _key(y, sr)

    progress('notes')
    _, _, notes = predict(wav, model, onset_threshold=0.5, frame_threshold=0.3,
                          minimum_note_length=80)

    grid = []
    for a, b in zip(bt[:-1], bt[1:]):
        grid += [a, (a + b) / 2]
    grid = np.array(grid + [bt[-1]])

    def line(sel):
        sel = sorted(sel, key=lambda n: n[0])
        out = [None] * (len(grid) - 1)
        j = 0
        for i in range(len(grid) - 1):
            lo, hi = grid[i] - 0.06, grid[i + 1] - 0.06
            while j < len(sel) and sel[j][0] < lo:
                j += 1
            k, cand = j, []
            while k < len(sel) and sel[k][0] < hi:
                cand.append(sel[k])
                k += 1
            if cand:
                out[i] = max(cand, key=lambda n: n[3])[2]
        return out

    bass = line([n for n in notes if n[2] < 52])
    # octave doublings make the bass jump around: fold into one octave (B1..A#2)
    bass = [None if p is None else 35 + (p - 35) % 12 for p in bass]
    lead = line([n for n in notes if 55 <= n[2] <= 91])
    has_bass = sum(p is not None for p in bass) > 0.1 * len(bass)
    nslots = len(grid) - 1
    n = max(8, nslots // 8 * 8)
    bass = (bass + [None] * 8)[:n]
    lead = (lead + [None] * 8)[:n]

    def music(seq, sus):
        return ' |\n'.join(_bar(seq[i:i + 8], sus, flats) for i in range(0, n, 8))

    key_name = (FLAT_NAMES if flats else NAMES)[tonic]
    key_label = key_name + (' мажор' if mode == 'maj' else ' минор')
    ly_tonic = (LY_FLAT if flats else LY_SHARP)[tonic]
    ly_mode = '\\major' if mode == 'maj' else '\\minor'
    # most used pitch classes = practical scale for the player
    pcs = collections.Counter(nt[2] % 12 for nt in notes)
    top = sorted([pc for pc, _ in pcs.most_common(7)], key=lambda pc: (pc - tonic) % 12)
    scale = ' '.join((FLAT_NAMES if flats else NAMES)[pc] for pc in top)
    bpm = int(round(tempo))

    staves = (
        '\\new Staff \\with { instrumentName = "Мелодия" } { \\clef "treble_8" \\key %s %s '
        '\\time 4/4 \\tempo 4 = %d\n%s \\bar "|." }\n' % (ly_tonic, ly_mode, bpm, music(lead, True)))
    if has_bass:
        staves += ('\\new Staff \\with { instrumentName = "Бас" } { \\clef "bass_8" \\key %s %s '
                   '\\time 4/4\n%s \\bar "|." }\n' % (ly_tonic, ly_mode, music(bass, False)))

    src = r'''\version "2.24.0"
\header { title = "%s" subtitle = "Автоматическая черновая транскрипция"
 composer = "%s · ♩ ≈ %d" tagline = ##f }
\paper { #(set-paper-size "a4") }
\markup \column { \vspace #0.4
 \line { \bold "Чаще всего звучат:" "%s" }
 \line { \italic "Ноты квантованы к восьмым; мелодия одноголосная, аккорды и бенды не переданы." }
 \line { \italic "Сильная доля определена приблизительно. Сверяйте на слух." }
 \vspace #1 }
\score { << %s >> \layout { } \midi { } }
''' % (_esc(title)[:80], key_label, bpm, scale, staves)

    progress('engrave')
    try:
        from gpfile import write_gp5
        write_gp5(os.path.join(work, 'score.gp5'), title, bpm, key_name, mode, lead, bass,
                  n // 8, has_bass)
    except Exception:  # noqa: BLE001 — tab export must never break the score
        import logging
        logging.getLogger('rezka-notes').exception('gp5 export failed')
    ly = os.path.join(work, 'score.ly')
    with open(ly, 'w', encoding='utf-8') as f:
        f.write(src)
    subprocess.run([lilypond_bin, '-s', '--pdf', '--png', '-dresolution=110',
                    '-o', os.path.join(work, 'score'), ly],
                   check=True, timeout=600, cwd=work)
    midi = os.path.join(work, 'score.midi')
    if os.path.exists(midi):
        os.replace(midi, os.path.join(work, 'score.mid'))
    midi = os.path.join(work, 'score.mid')
    pages = sorted((f for f in os.listdir(work) if f.startswith('score') and f.endswith('.png')),
                   key=lambda f: int(''.join(c for c in f if c.isdigit()) or 0))
    return Result(pdf=os.path.join(work, 'score.pdf'), midi=midi, key=key_label, tempo=bpm,
                  bars=n // 8, seconds=seconds, scale_notes=scale, workdir=work, pages=pages)


def cleanup(res_or_dir):
    d = res_or_dir.workdir if isinstance(res_or_dir, Result) else res_or_dir
    shutil.rmtree(d, ignore_errors=True)


if __name__ == '__main__':
    import sys
    r = transcribe(sys.argv[1], title=os.path.basename(sys.argv[1]),
                   lilypond_bin=sys.argv[2] if len(sys.argv) > 2 else 'lilypond')
    print(r)
