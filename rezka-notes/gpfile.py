"""Guitar Pro 5 export: guitar + bass tablature from the quantized eighth-note grid."""
import guitarpro as gp

GUITAR = [64, 59, 55, 50, 45, 40]   # E4 B3 G3 D3 A2 E2 (string 1 = high E)
BASS = [43, 38, 33, 28]             # G2 D2 A2 E1
MAX_FRET = 20
ENC = 'cp1251'
DUR = {8: (1, False), 6: (2, True), 4: (2, False), 3: (4, True), 2: (4, False), 1: (8, False)}


def _split(k):
    out = []
    for d in (8, 6, 4, 3, 2, 1):
        while k >= d:
            out.append(d)
            k -= d
    return out


def _fit(p, tuning):
    lo, hi = tuning[-1], tuning[0] + MAX_FRET
    while p < lo:
        p += 12
    while p > hi:
        p -= 12
    return p


def _place(p, tuning, prev_fret):
    best = None
    for s, open_p in enumerate(tuning):
        f = p - open_p
        if 0 <= f <= MAX_FRET:
            cost = abs(f - prev_fret) + (0.5 if f == 0 else 0) + f * 0.05
            if best is None or cost < best[0]:
                best = (cost, s + 1, f)
    return best[1], best[2]


def _events(slots, sustain):
    ev = []
    for p in slots:
        if p is None and ev and (sustain or ev[-1][0] is None):
            ev[-1][1] += 1
        elif p is not None and ev and sustain and ev[-1][0] == p:
            ev[-1][1] += 1
        else:
            ev.append([p, 1])
    return ev


def _key(tonic_name, mode):
    name = tonic_name.replace('#', 'Sharp').replace('b', 'Flat') if len(tonic_name) > 1 else tonic_name
    member = f'{name}{"Major" if mode == "maj" else "Minor"}'
    return getattr(gp.KeySignature, member, gp.KeySignature.CMajor)


def _track(song, number, name, tuning, instrument, seq, sustain, nbars, color):
    t = gp.Track(song, number=number, name=name,
                 strings=[gp.GuitarString(i + 1, v) for i, v in enumerate(tuning)],
                 channel=gp.MidiChannel(channel=number - 1, effectChannel=number + 7,
                                        instrument=instrument),
                 color=gp.Color(*color))
    t.measures = [gp.Measure(t, h) for h in song.measureHeaders]
    prev_fret = 5
    for b in range(nbars):
        voice = t.measures[b].voices[0]
        for p, k in _events(seq[b * 8:(b + 1) * 8], sustain):
            parts = _split(k)
            pos = None
            if p is not None:
                pos = _place(_fit(p, tuning), tuning, prev_fret)
                prev_fret = pos[1] or prev_fret
            for j, d in enumerate(parts):
                val, dotted = DUR[d]
                beat = gp.Beat(voice, duration=gp.Duration(value=val, isDotted=dotted),
                               status=gp.BeatStatus.rest if p is None else gp.BeatStatus.normal)
                if p is not None:
                    note = gp.Note(beat, value=pos[1], string=pos[0], velocity=95,
                                   type=gp.NoteType.tie if j > 0 else gp.NoteType.normal)
                    beat.notes.append(note)
                voice.beats.append(beat)
    return t


def _txt(s):
    # GP5 stores single-byte strings; cp1251 keeps Cyrillic readable in Guitar Pro
    return s.encode(ENC, 'replace').decode(ENC)


def write_gp5(path, title, bpm, tonic_name, mode, lead, bass, nbars, has_bass):
    song = gp.Song(title=_txt(title[:80]), subtitle='Автоматическая черновая транскрипция',
                   tab='REZKA Notes', tempo=int(bpm), key=_key(tonic_name, mode))
    song.tracks = []
    song.measureHeaders = []
    for i in range(nbars):
        h = gp.MeasureHeader(number=i + 1, start=960 + i * 3840,
                             timeSignature=gp.TimeSignature(4, gp.Duration(4)))
        song.measureHeaders.append(h)
    song.tracks.append(_track(song, 1, 'Гитара', GUITAR, 29, lead, True, nbars, (220, 60, 60)))
    if has_bass:
        song.tracks.append(_track(song, 2, 'Бас', BASS, 33, bass, False, nbars, (60, 110, 220)))
    try:
        gp.write(song, path, version=(5, 1, 0), encoding=ENC)
    except Exception:
        import os
        if os.path.exists(path):
            os.remove(path)
        raise
    return path
