# Ren'Py in Mikage (iOS)

This folder builds `RenPyRuntime.framework` for [Mikage](https://github.com/Mikage-Next/Mikage-Next).
Mikage's `scripts/build-renpy-ios.sh` drives it; it is not used by Ren'Py's
own desktop, Android or renpy-build builds.

- `MikageRenPyRuntime.h/.mm`: the host API. Python and Ren'Py run on their
  own stack on the main thread (`MikageRenPyFiber.S`); each step resumes
  Ren'Py until it presents a frame or waits.
- `MikageRenPyHooks.h`: force-included into Ren'Py's C so `SDL_WaitEvent`,
  `SDL_PollEvent`, `SDL_Delay` and `SDL_GL_SwapWindow` hand control back to
  the app.
- `MikageRenPyStubs.m`: `IAPHelper` and `Age`, the Objective-C classes
  Ren'Py looks up on iOS (renpy-build's Xcode project normally has them).
  They report no App Store purchases and no age range.
- `mikage_session.py`: runs `renpy.py` for one game with Mikage's save folder.
- `CMakeLists.txt`: compiles every module in `src/Setup` (from
  `python setup.py generate`) as a built-in module, with CPython 3.12,
  pyobjus and the dependencies in `vcpkg.json`. SDL3 is Mikage's shared
  SDL3.framework; OpenGL ES comes from MetalANGLE, never Apple's OpenGLES.
- `python/`: CPython 3.12 cross-build pieces for iOS, after renpy-build
  (`cross-darwin.diff` patches `configure` directly, so no autoreconf).
- `pylib/`: pure-Python packages Ren'Py imports at startup, shipped next to
  it: `six.py` 1.17.0 (MIT, unmodified from PyPI) and `certifi` 2026.11.20
  (MPL-2.0, unmodified from PyPI, tests left out). Ren'Py verifies TLS with
  certifi's bundle when truststore isn't there (`renpy/compat/ca.py`).

Limits for now: one Ren'Py game per app launch (Python can't be restarted
in a process), no Live2D.

Changes outside this folder:

- `src/renpygl.h` takes GL ES types from MetalANGLE when `RENPY_MIKAGE` is
  defined.
- Python 2 compatibility for games made before Ren'Py 8 (GPL-3.0-or-later,
  marked "Mikage" in each file): `renpy/compat/mikage_py2.py` (new), with
  hooks in `renpy/compat/fixes.py` (`except E, e:`, `exec` statements,
  `ur""`), `renpy/importer.py` (the same fixes for the game's own `.py`
  modules), `renpy/exports/loaderexports.py` (`renpy.file()` lines are text
  for those games) and `renpy/__init__.py`. It also maps Python 2 module
  names (`cPickle`, `StringIO`, `urllib2`, ...) to their Python 3 modules.
