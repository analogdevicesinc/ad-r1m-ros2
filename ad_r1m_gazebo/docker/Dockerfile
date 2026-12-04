# syntax=docker/dockerfile:1
#
# AD-R1M simulation image: Gazebo Harmonic + the AD-R1M simulation packages, for a PC (amd64).
#
# Separate from docker/Dockerfile, which builds the robot images; nothing here is used on the
# robot. Build from the repository root (`./sim.sh image` does this for you):
#
#   docker build -f ad_r1m_gazebo/docker/Dockerfile -t ad-r1m-sim:humble .
#   docker build -f ad_r1m_gazebo/docker/Dockerfile --build-arg ROS_DISTRO=jazzy -t ad-r1m-sim:jazzy .
#   docker build -f ad_r1m_gazebo/docker/Dockerfile --target dev -t ad-r1m-sim:humble-dev .
#
# Targets:
#   sim (default)  the AD-R1M packages are built into the image: run the simulation as is
#   dev            all dependencies, no AD-R1M code: the repo is mounted and built in the
#                  container (compose.dev.yaml, `./sim.sh build`)
#
# Humble + Harmonic is not an official pairing: ros_gz comes from the OSRF apt repo
# (ros-humble-ros-gzharmonic-*) and gz_ros2_control is built from source (setup-gz-apt.sh,
# rosdep_humble_harmonic.yaml, repos_humble_harmonic.vcs). Jazzy + Harmonic is all apt, except
# vector_pursuit_controller (repos_jazzy_harmonic.vcs).

ARG ROS_DISTRO=humble

####################################################################################################
# base: ROS, the Gazebo Harmonic apt sources and the rosdep keys

FROM ros:${ROS_DISTRO} AS base
ARG ROS_DISTRO
ARG GZ_VERSION=harmonic

# GZ_VERSION must be an ENV: gz_ros2_control's package.xml picks its dependencies with it, both
# for rosdep and for colcon
ENV GZ_VERSION=${GZ_VERSION} \
    DEBIAN_FRONTEND=noninteractive
SHELL ["/bin/bash", "-o", "pipefail", "-c"]

COPY ad_r1m_gazebo/docker/setup-gz-apt.sh ad_r1m_gazebo/docker/rosdep_humble_harmonic.yaml \
     /opt/ad_r1m_sim/docker/
COPY rosdep.yaml /opt/ad_r1m_sim/docker/rosdep_ad_r1m.yaml
RUN /opt/ad_r1m_sim/docker/setup-gz-apt.sh \
 && echo "yaml file:///opt/ad_r1m_sim/docker/rosdep_ad_r1m.yaml" \
      > /etc/ros/rosdep/sources.list.d/01-ad_r1m.list \
 && rosdep update --rosdistro "${ROS_DISTRO}" \
 && rm -rf /var/lib/apt/lists/*

####################################################################################################
# underlay: packages that have no binary for this ROS distro + Gazebo pair, built from source

FROM base AS underlay
ARG ROS_DISTRO

COPY ad_r1m_gazebo/docker/repos_*.vcs /opt/ad_r1m_sim/docker/
WORKDIR /opt/ad_r1m_underlay
RUN set -e; mkdir -p src; \
    vcs_file="/opt/ad_r1m_sim/docker/repos_${ROS_DISTRO}_${GZ_VERSION}.vcs"; \
    if [ -f "$vcs_file" ]; then vcs import --input "$vcs_file" src; fi; \
    # demos/tests of gz_ros2_control have dependencies that don't exist on Humble
    pkgs=$(colcon list --names-only --base-paths src | grep -vE '(_demos|_tests)$|^ign_' | tr '\n' ' ' || true); \
    echo "$pkgs" > packages.txt; \
    if [ -n "${pkgs// /}" ]; then \
      apt-get update; \
      source "/opt/ros/${ROS_DISTRO}/setup.bash"; \
      rosdep install -y --ignore-src \
        --from-paths $(colcon list --paths-only --base-paths src --packages-up-to $pkgs); \
      colcon build --packages-up-to $pkgs \
        --cmake-args -DCMAKE_BUILD_TYPE=Release -DBUILD_TESTING=OFF; \
      rm -rf build log src /var/lib/apt/lists/*; \
    fi

####################################################################################################
# manifests: only the package.xml files of the repo, so the dependency layer below stays cached
# when only code changes

FROM base AS manifests
COPY . /tmp/repo
RUN cd /tmp/repo \
 && find . -name package.xml -print0 | while IFS= read -r -d '' f; do \
      mkdir -p "/tmp/manifests/$(dirname "$f")" && cp "$f" "/tmp/manifests/$f"; done

####################################################################################################
# dev: every dependency of the simulation packages, the entrypoint and the healthcheck

FROM underlay AS dev
ARG ROS_DISTRO
# The packages built into the `sim` image (and by `./sim.sh build` in dev mode)
ARG SIM_PACKAGES="ad_r1m_sim ad_r1m_examples ad_r1m_perception_cuvslam"
ENV SIM_PACKAGES=${SIM_PACKAGES}

COPY --from=manifests /tmp/manifests /tmp/manifests
RUN set -e; source "/opt/ros/${ROS_DISTRO}/setup.bash"; \
    apt-get update; \
    paths=$(colcon list --paths-only --base-paths /tmp/manifests --packages-up-to ${SIM_PACKAGES}); \
    # packages built in the underlay must not be installed from apt (on Humble the apt
    # gz_ros2_control is the Fortress build)
    skip=$(cat /opt/ad_r1m_underlay/packages.txt); \
    rosdep install -y --ignore-src --from-paths $paths ${skip:+--skip-keys "$skip"}; \
    rm -rf /var/lib/apt/lists/* /tmp/manifests

COPY ad_r1m_gazebo/docker/setup.bash /opt/ad_r1m_sim/setup.bash
COPY ad_r1m_gazebo/docker/ros_entrypoint.sh /ros_entrypoint.sh
COPY ad_r1m_gazebo/docker/sim-healthcheck.sh /usr/local/bin/sim-healthcheck
RUN echo 'source /opt/ad_r1m_sim/setup.bash' >> /root/.bashrc \
 && mkdir -p /ros2_ws/src /ros2_ws/install

WORKDIR /ros2_ws
ENV DEBIAN_FRONTEND=
ENTRYPOINT ["/ros_entrypoint.sh"]
CMD ["bash"]

####################################################################################################
# sim: dev + the AD-R1M simulation packages built in (the default target)

FROM dev AS sim
COPY . /ros2_ws/src/ad_r1m_ros2
RUN set -e; source /opt/ad_r1m_sim/setup.bash; \
    colcon build --packages-up-to ${SIM_PACKAGES} \
      --cmake-args -DCMAKE_BUILD_TYPE=Release -DBUILD_TESTING=OFF; \
    rm -rf build log
