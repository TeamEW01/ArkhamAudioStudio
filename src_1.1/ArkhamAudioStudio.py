import multiprocessing, sys


def selftest():
    """python ArkhamAudioStudio.py --selftest : checks that every module and the audio backend load."""
    import tempfile, pathlib
    from aas import audio, i18n, wad, wem, project, importer, builder, akbank, wwise, tools, gui, pack, diagnostics, launcher, art  # noqa: F401
    i18n.load_all()
    d = pathlib.Path(tempfile.mkdtemp())
    audio.make_test_tone(d / "a.wav", 0.5, 44100)
    dur = audio.convert(d / "a.wav", d / "b.wav", 1, 32000, None)
    print("SELFTEST OK", len(i18n.LANGS), "languages, converted", round(dur, 2), "s | art:", art.available(), "| assets:", [p.name for p in (art.find_asset("background"), art.find_asset("icon")) if p])


if __name__ == "__main__":
    multiprocessing.freeze_support()
    if "--selftest" in sys.argv:
        selftest()
    else:
        from aas.gui import main
        main()
