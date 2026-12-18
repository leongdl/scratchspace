# syntax=docker/dockerfile:1
# SideFX Houdini 19.0.455 (Python 3.7 build) for AWS Deadline Cloud container
# rendering with hython, Mantra and Karma.
#
# Base: centos:7.9.2009. SideFX built Houdini 19.0 for Linux with GCC 9.3 on
# CentOS 7 (glibc 2.17) and ships its own Qt, Python 3.7, USD and VFX
# libraries in $HFS/dsolib, so it needs only X11, OpenGL and a few system
# libraries. aswf/ci-base:2021 would add about 9 GB of compilers and build
# libraries Houdini never loads, to an image a small fleet has to pull.
#
# Build with:
#   docker build --build-context installers=DIR -t houdini19:19.0.455 .
# DIR holds houdini-19.0.455-linux_x86_64_gcc9.3.tar.gz. The archive is bind
# mounted read-only during the install and never enters a layer.

FROM centos:7.9.2009

# --- System libraries ---
# CentOS 7 reached end of life in June 2024 and its mirror network is gone, so
# yum is pointed at the frozen 7.9.2009 tree on vault.centos.org. These are the
# libraries `ldd` finds missing from Houdini's binaries and DSOs on this base.
RUN sed -i -e 's|^mirrorlist=|#mirrorlist=|' \
           -e 's|^#\?baseurl=http://mirror.centos.org/centos/$releasever|baseurl=http://vault.centos.org/7.9.2009|' \
           /etc/yum.repos.d/CentOS-Base.repo \
    && yum install -y which file tar gzip bc tcsh \
        mesa-libGL mesa-libGLU mesa-libEGL libglvnd-glx libglvnd-egl \
        libX11 libXext libSM libICE libXrender libXtst libXi libXfixes libXt libXmu \
        libXdamage libXcursor libXcomposite libXrandr libXinerama libXScrnSaver \
        libxcb libxkbcommon libxkbcommon-x11 xcb-util xcb-util-image \
        xcb-util-keysyms xcb-util-renderutil xcb-util-wm \
        fontconfig freetype dejavu-sans-fonts libgomp libatomic \
        nss nspr dbus-libs alsa-lib pulseaudio-libs libnsl \
        numactl-libs libglvnd-opengl pciutils-libs \
    && yum clean all \
    && rm -rf /var/cache/yum

# --- Houdini 19.0.455 ---
COPY --chmod=0755 scripts/install_houdini19.sh /opt/houdini-container/scripts/
RUN --mount=type=bind,from=installers,target=/installers,ro \
    bash /opt/houdini-container/scripts/install_houdini19.sh

# --- Environment ---
# docker exec starts from a clean environment, so everything a render needs is
# set here (what houdini_setup_bash sets, plus a writable HOME). The license
# server (SESI_LMHOST) is deliberately not set: Deadline Cloud usage-based
# licensing or a queue environment supplies it at run time. HOME and the
# Houdini temp dir are world-writable so Houdini runs as root, as the
# rootless-docker remapped root, or as an arbitrary UID.
ENV HFS=/opt/hfs19.0 \
    H=/opt/hfs19.0 \
    HB=/opt/hfs19.0/bin \
    HDSO=/opt/hfs19.0/dsolib \
    HH=/opt/hfs19.0/houdini \
    HHC=/opt/hfs19.0/houdini/config \
    HT=/opt/hfs19.0/toolkit \
    HSB=/opt/hfs19.0/houdini/sbin \
    PATH=/opt/hfs19.0/bin:/usr/local/bin:/usr/local/sbin:/usr/sbin:/usr/bin:/sbin:/bin \
    HOME=/var/tmp/houdini-home \
    HOUDINI_TEMP_DIR=/var/tmp/houdini-temp \
    HOUDINI_NO_START_PAGE_SPLASH=1 \
    HOUDINI_ANONYMOUS_STATISTICS=0 \
    QT_QPA_PLATFORM=offscreen \
    LANG=en_US.UTF-8 \
    LC_ALL=en_US.UTF-8
RUN mkdir -p /var/tmp/houdini-home /var/tmp/houdini-temp && chmod 1777 /var/tmp/houdini-home /var/tmp/houdini-temp

COPY --chmod=0755 scripts/verify.sh /opt/houdini-container/scripts/
RUN bash /opt/houdini-container/scripts/verify.sh

CMD ["sleep", "infinity"]
