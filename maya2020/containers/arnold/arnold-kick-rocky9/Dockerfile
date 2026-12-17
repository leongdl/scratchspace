# syntax=docker/dockerfile:1
# Standalone Arnold (kick) for rendering .ass files on AWS Deadline Cloud.
#
# The Arnold core comes from an MtoA installer (MtoA-*-linux-*.run): its
# payload carries kick, libai and the core plug-ins. Only those are installed;
# Maya is not. Arnold 7.5 needs glibc 2.25 and a newer libstdc++ than CentOS 7
# has, so this uses Rocky Linux 9.
#
# Build with:
#   docker build --build-context installers=DIR -t arnold-kick:7.5 .
# DIR holds MtoA-*-linux-*.run (directly or one level down).

FROM rockylinux:9

RUN dnf install -y --setopt=install_weak_deps=False \
        tar gzip file binutils libgomp libatomic libX11 libXext libXrender \
        libSM libICE fontconfig freetype \
    && dnf clean all && rm -rf /var/cache/dnf \
    && rm -f /usr/lib64/libudev.so.1 /usr/lib64/libudev.so.1.*
# libudev is removed on purpose. FlexNet (libadlmint.so) scans devices through
# it while computing the host ID; under rootless Docker that scan aborts kick
# with "realloc(): invalid pointer" inside udev_enumerate_scan_devices. Without
# libudev FlexNet uses its fallback and the checkout succeeds. Nothing else in
# this image needs it.

COPY --chmod=0755 scripts/install_kick.sh /opt/arnold-container/
RUN --mount=type=bind,from=installers,target=/installers,ro \
    bash /opt/arnold-container/install_kick.sh

# Thin-client licensing: CLM reads the Arnold product key from the .pit file
# the XML names. The license server address (ADSKFLEX_LICENSE_FILE) is
# supplied at run time by the worker; it is never baked in.
ENV ARNOLD_ROOT=/opt/arnold \
    PATH=/opt/arnold/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin \
    ARNOLD_PLUGIN_PATH=/opt/arnold/plugins \
    AUTODESK_ADLM_THINCLIENT_ENV=/opt/arnold/AdlmThinClientCustomEnv.xml \
    ARNOLD_ADP_DISABLE=1 \
    ARNOLD_LICENSE_ORDER=network \
    LANG=C.UTF-8

COPY --chmod=0755 scripts/verify_kick.sh /opt/arnold-container/
RUN bash /opt/arnold-container/verify_kick.sh

CMD ["sleep", "infinity"]
