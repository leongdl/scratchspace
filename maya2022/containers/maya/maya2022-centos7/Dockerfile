# syntax=docker/dockerfile:1
# Autodesk Maya 2022.4 with Arnold (MtoA 5.0, Arnold 7.0) for AWS Deadline Cloud
# container rendering.
#
# Base: aswf/ci-base:2022, CentOS 7.9 with the VFX Reference Platform CY2022
# libraries. Maya 2022 lists CentOS 7.9 and RHEL 8 among its supported
# Linux systems and was built on the CentOS 7 toolchain, so this is the
# closest match that keeps the same glibc Maya 2022 targets.
#
# Build with:
#   docker build --build-context installers=DIR -t maya2022-mtoa:2022 .
# DIR holds Autodesk_Maya_2022*_Linux_64bit.tgz (directly or one level down).
# The archive is bind mounted read-only during the install and never enters a
# layer.

FROM aswf/ci-base:2022

# --- System libraries ---
# CentOS 7 reached end of life in June 2024 and its mirror network is gone, so
# yum is pointed at the frozen 7.9.2009 tree on vault.centos.org. EPEL 7 lives
# on the Fedora archive for the same reason. The SCLo, CUDA and testing repos
# are not needed and their mirrors are gone or slow, so they are disabled. Only
# packages the base image lacks are installed: naming an installed one makes
# yum upgrade it, and the base image's i686 copies of the X11 libraries then
# block the upgrade.
RUN sed -i -e 's|^mirrorlist=|#mirrorlist=|' \
           -e 's|^#\?baseurl=http://mirror.centos.org/centos/$releasever|baseurl=http://vault.centos.org/7.9.2009|' \
           /etc/yum.repos.d/CentOS-Base.repo \
    && sed -i -e 's|^metalink=|#metalink=|' \
           -e 's|^#\?baseurl=http://download.fedoraproject.org/pub/epel/7|baseurl=https://archives.fedoraproject.org/pub/archive/epel/7|' \
           /etc/yum.repos.d/epel.repo \
    && yum-config-manager --disable cuda epel-testing 'centos-sclo-rh*' > /dev/null \
    && missing="" \
    && for p in which file binutils unzip tar gzip tcsh \
        libXp libXmu libXpm libXi libXinerama libXrandr libXcursor libXcomposite \
        libXdamage libXtst libXScrnSaver libXrender libXext libXt libSM libICE libX11 \
        libxkbcommon libxkbcommon-x11 xcb-util xcb-util-image xcb-util-keysyms \
        xcb-util-renderutil xcb-util-wm \
        mesa-libGL mesa-libGLU mesa-libEGL libglvnd-glx libglvnd-egl \
        fontconfig freetype libpng12 libpng libtiff libjpeg-turbo \
        gamin audiofile e2fsprogs-libs nss nspr openssl-libs \
        alsa-lib pulseaudio-libs libgomp libatomic \
        xorg-x11-fonts-ISO8859-1-75dpi xorg-x11-fonts-ISO8859-1-100dpi dejavu-sans-fonts; do \
        rpm -q "$p.x86_64" > /dev/null 2>&1 || rpm -q "$p.noarch" > /dev/null 2>&1 || missing="$missing $p"; \
    done \
    && echo "Installing:$missing" \
    && { [ -z "$missing" ] || yum install -y $missing; } \
    && yum clean all \
    && rm -rf /var/cache/yum

# --- Maya 2022 and MtoA ---
COPY --chmod=0755 scripts/install_maya2022.sh /opt/maya-container/scripts/
RUN --mount=type=bind,from=installers,target=/installers,ro \
    bash /opt/maya-container/scripts/install_maya2022.sh

# --- Environment ---
# docker exec starts from a clean environment, so everything a render needs is
# set here. License server addresses (ADSKFLEX_LICENSE_FILE) are deliberately
# not set: Deadline Cloud usage-based licensing or a queue environment supplies
# them at run time.
ENV MAYA_LOCATION=/usr/autodesk/maya2022 \
    PATH=/usr/local/bin:/usr/local/sbin:/usr/sbin:/usr/bin:/sbin:/bin:/usr/autodesk/maya2022/bin:/usr/autodesk/arnold/maya2022/bin \
    MAYA_MODULE_PATH=/usr/autodesk/modules/maya/2022 \
    AUTODESK_ADLM_THINCLIENT_ENV=/usr/autodesk/maya2022/AdlmThinClientCustomEnv.xml \
    MAYA_DISABLE_CIP=1 \
    MAYA_DISABLE_CER=1 \
    MAYA_DISABLE_ADP=1 \
    MAYA_NO_HOME=1 \
    MAYA_APP_DIR=/var/tmp/maya-app-dir \
    LANG=en_US.UTF-8 \
    LC_ALL=en_US.UTF-8

# World-writable so Maya works as root, as the rootless-docker remapped root,
# or as an arbitrary UID with no home directory.
RUN mkdir -p /var/tmp/maya-app-dir && chmod 1777 /var/tmp/maya-app-dir

COPY --chmod=0755 scripts/verify.sh /opt/maya-container/scripts/
RUN bash /opt/maya-container/scripts/verify.sh

CMD ["sleep", "infinity"]
