"""Merges all built-in languages."""
from .langs import en, pl, de, fr, es, pt, it, ru, uk, tr, cs, nl, zh_CN, ja, ko, extra, extra2, extra3, extra4, extra5, extra6, extra7, extra8, extra9, extra10

DATA = {}
for _m in (en, pl, de, fr, es, pt, it, ru, uk, tr, cs, nl, zh_CN, ja, ko):
    DATA.update(_m.DATA)
for _code, _vals in extra.T.items():
    DATA[_code].update(dict(zip(extra.K, _vals)))
for _code, _vals in extra2.T.items():
    DATA[_code].update(dict(zip(extra2.K, _vals)))
for _code, _vals in extra3.T.items():
    DATA[_code].update(dict(zip(extra3.K, _vals)))
for _code, _vals in extra4.T.items():
    DATA[_code].update(dict(zip(extra4.K, _vals)))
for _code, _vals in extra5.T.items():
    DATA[_code].update(dict(zip(extra5.K, _vals)))
for _code, _vals in extra6.T.items():
    DATA[_code].update(dict(zip(extra6.K, _vals)))
for _code, _vals in extra7.T.items():
    DATA[_code].update(dict(zip(extra7.K, _vals)))
for _code, _vals in extra8.T.items():
    DATA[_code].update(dict(zip(extra8.K, _vals)))
for _code, _vals in extra9.T.items():
    DATA[_code].update(dict(zip(extra9.K, _vals)))
for _code, _vals in extra10.T.items():
    DATA[_code].update(dict(zip(extra10.K, _vals)))
