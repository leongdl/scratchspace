# syntax=docker/dockerfile:1
# Maxon Cinema 4D 2023.1.3 for AWS Deadline Cloud container rendering with
# Commandline (the headless renderer) and c4dpy (Cinema 4D's Python).
#
# Base: rockylinux:8. Cinema 4D 2023's Python 3.9 links libffi.so.6 (ctypes)
# and libcrypt.so.1, which Rocky 8 ships and Rocky 9 does not, and Rocky 8
# has webkit2gtk3, which Commandline links even without a GUI. Cinema 4D
# brings its own libstdc++ (GLIBCXX 3.4.27) and needs glibc 2.17 or later.
#
# Build with:
#   docker build --build-context installers=DIR -t cinema4d2023:2023.1.3 .
# DIR holds Cinema4D_2023_2023.1.3_Linux.sh. The installer is bind mounted
# read-only during the install and never enters a layer.

FROM rockylinux:8

# --- System libraries ---
# bzip2 for the Makeself installer; the rest is what `ldd` finds missing
# from Commandline and its modules on this base. Cinema 4D 2023's Python 3.9
# was built on CentOS 7: compat-openssl10 gives its _ssl and _hashlib
# modules libssl.so.10 and libcrypto.so.10.
# GTK and WebKit are linked by Commandline and c4d_base even with -nogui.
RUN dnf install -y \
        which file findutils procps-ng tar gzip bzip2 \
        libX11 libXext libXrandr libXi libXrender libXfixes libXcursor libXinerama \
        libXcomposite libXdamage mesa-libGL mesa-libGLU mesa-libEGL libglvnd-glx \
        gtk3 webkit2gtk3 libsoup libnotify avahi-libs libxcrypt compat-openssl10 \
        ncurses-compat-libs libnsl libffi fontconfig freetype dejavu-sans-fonts \
        glibc-langpack-en libgomp nss nspr alsa-lib xdg-user-dirs \
    && dnf clean all \
    && rm -rf /var/cache/dnf

# --- Cinema 4D 2023.1.3 ---
COPY --chmod=0755 scripts/install_cinema4d2023.sh /opt/c4d-container/scripts/
RUN --mount=type=bind,from=installers,target=/installers,ro \
    bash /opt/c4d-container/scripts/install_cinema4d2023.sh

# --- Environment ---
# What bin/setup_c4d_env sets, so docker exec (a clean environment) can run
# Commandline and c4dpy directly. The license server (g_licenseServerRLM) is
# deliberately not set: Deadline Cloud usage-based licensing or a queue
# environment supplies it at run time. HOME holds Cinema 4D's preferences and
# is world-writable so it runs as root, as the rootless-docker remapped root,
# or as an arbitrary UID.
ENV C4D_DIR=/opt/maxon/cinema4dr2023.103 \
    C4D_COMMANDLINE_EXECUTABLE=/opt/maxon/cinema4dr2023.103/bin/Commandline \
    LD_LIBRARY_PATH=/opt/maxon/cinema4dr2023.103/lib64:/opt/maxon/cinema4dr2023.103/bin/resource/modules/python/libs/python39.linux64.framework/lib64 \
    PYTHONPATH=/opt/maxon/cinema4dr2023.103/bin/resource/modules/python/libs/python39.linux64.framework/lib/python3.9/lib-dynload \
    PATH=/opt/maxon/cinema4dr2023.103/bin:/usr/local/bin:/usr/local/sbin:/usr/sbin:/usr/bin:/sbin:/bin \
    HOME=/var/tmp/c4d-home \
    LANG=en_US.UTF-8 \
    LC_ALL=en_US.UTF-8 \
    LC_NUMERIC=en_US.UTF-8
RUN mkdir -p /var/tmp/c4d-home && chmod 1777 /var/tmp/c4d-home

COPY --chmod=0755 scripts/verify.sh scripts/warm_prefs.sh /opt/c4d-container/scripts/
RUN bash /opt/c4d-container/scripts/verify.sh \
    && bash /opt/c4d-container/scripts/warm_prefs.sh

CMD ["sleep", "infinity"]
