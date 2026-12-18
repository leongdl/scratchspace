# syntax=docker/dockerfile:1
# Foundry Nuke 12.2v9 for AWS Deadline Cloud container rendering.
#
# Base: centos:7.9.2009. Foundry qualifies Nuke 12.2 on CentOS 7.4-7.6 (its VFX
# Platform 2019 libraries need 7.4 or later); 7.9, the last CentOS 7, runs it.
# Nuke ships its libraries (Qt 5.12, Python 2.7,
# OpenEXR, OCIO) beside the binary, so it needs only the X11, OpenGL and audio
# system libraries. aswf/ci-base:2020 would add several GB of compilers and
# build libraries Nuke never loads, to an image a small fleet has to pull.
#
# Build with:
#   docker build --build-context installers=DIR -t nuke12:12.2v9 .
# DIR holds Nuke12.2v9-linux-x86_64.tgz (or the .run it contains). The archive
# is bind mounted read-only during the install and never enters a layer.

FROM centos:7.9.2009

# --- System libraries ---
# CentOS 7 reached end of life in June 2024 and its mirror network is gone, so
# yum is pointed at the frozen 7.9.2009 tree on vault.centos.org. These are the
# libraries `ldd` finds missing from Nuke's binaries and plugins on this base.
RUN sed -i -e 's|^mirrorlist=|#mirrorlist=|' \
           -e 's|^#\?baseurl=http://mirror.centos.org/centos/$releasever|baseurl=http://vault.centos.org/7.9.2009|' \
           /etc/yum.repos.d/CentOS-Base.repo \
    && yum install -y which file tar gzip \
        mesa-libGL mesa-libGLU mesa-libEGL libglvnd-glx libglvnd-egl \
        libX11 libXext libSM libICE libXv libXrender libXtst libXi libXfixes \
        libXdamage libXcursor libXcomposite libXrandr libXinerama \
        libxcb libxkbcommon libxkbcommon-x11 xcb-util xcb-util-image \
        xcb-util-keysyms xcb-util-renderutil xcb-util-wm \
        fontconfig freetype dejavu-sans-fonts libgomp \
        alsa-lib pulseaudio-libs pulseaudio-libs-glib2 avahi-libs \
    && yum clean all \
    && rm -rf /var/cache/yum

# --- Nuke 12.2v9 ---
COPY --chmod=0755 scripts/install_nuke12.sh /opt/nuke-container/scripts/
RUN --mount=type=bind,from=installers,target=/installers,ro \
    bash /opt/nuke-container/scripts/install_nuke12.sh

# --- Environment ---
# docker exec starts from a clean environment, so everything a render needs is
# set here. The license server (foundry_LICENSE) is deliberately not set:
# Deadline Cloud usage-based licensing or a queue environment supplies it at
# run time. HOME and the Nuke temp dir are world-writable so Nuke runs as root,
# as the rootless-docker remapped root, or as an arbitrary UID. Nuke's Python 2.7
# writes .pyc files next to imported modules; PYTHONDONTWRITEBYTECODE keeps
# root-owned .pyc files out of the bind-mounted job bundle.
ENV NUKE_LOCATION=/usr/local/Nuke12.2v9 \
    PATH=/usr/local/Nuke12.2v9:/usr/local/bin:/usr/local/sbin:/usr/sbin:/usr/bin:/sbin:/bin \
    HOME=/var/tmp/nuke-home \
    NUKE_TEMP_DIR=/var/tmp/nuke-temp \
    QT_QPA_PLATFORM=offscreen \
    PYTHONDONTWRITEBYTECODE=1 \
    LANG=en_US.UTF-8 \
    LC_ALL=en_US.UTF-8
RUN mkdir -p /var/tmp/nuke-home /var/tmp/nuke-temp && chmod 1777 /var/tmp/nuke-home /var/tmp/nuke-temp

COPY --chmod=0755 scripts/verify.sh /opt/nuke-container/scripts/
RUN bash /opt/nuke-container/scripts/verify.sh

CMD ["sleep", "infinity"]
