# Third-party notices

Development uses [Python](https://docs.python.org/3/license.html), [Qt for Python and Shiboken](https://doc.qt.io/qtforpython-6/licenses.html), [Homebrew's libmpv](https://formulae.brew.sh/formula/mpv), and [FFmpeg](https://ffmpeg.org/legal.html) through libmpv. The supplied PySide6 Essentials and Shiboken wheels are available under Qt's open-source licensing terms. mpv can be built with GPL or LGPL configurations. FFmpeg's licensing depends on the enabled build options and external libraries.

Before bundling native dependencies for public distribution, audit the licenses of each selected binary and transitive dependency, preserve the required license notices, and fulfill the corresponding source distribution and relinking obligations. This prototype uses system-installed binaries for development.
