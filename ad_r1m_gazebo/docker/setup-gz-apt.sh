#!/usr/bin/env bash

# Prepare apt and rosdep for a Gazebo simulation image.
#
# Called from the base stage of ad_r1m_gazebo/docker/Dockerfile, before `rosdep update`, with
# ROS_DISTRO and GZ_VERSION in the environment. Only Humble + Harmonic needs work: the Harmonic builds for Humble
# (ros-humble-ros-gzharmonic-*) come from the OSRF apt repo, and rosdep must be told to pick them
# instead of the Fortress packages it maps ros_gz to by default.
#
# Jazzy pairs with Harmonic officially (everything comes from the ROS repo), so it exits without
# changing anything. An empty GZ_VERSION does the same.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROSDEP_FILE="$SCRIPT_DIR/rosdep_humble_harmonic.yaml"

OSRF_KEY_URL=https://packages.osrfoundation.org/gazebo.gpg
OSRF_KEYRING=/usr/share/keyrings/pkgs-osrf-archive-keyring.gpg
OSRF_LIST=/etc/apt/sources.list.d/gazebo-stable.list
ROSDEP_LIST=/etc/ros/rosdep/sources.list.d/00-gz-harmonic.list

ROS_DISTRO="${ROS_DISTRO:?ROS_DISTRO is not set}"
GZ_VERSION="${GZ_VERSION:-}"

case "$ROS_DISTRO:$GZ_VERSION" in
    *:)
        echo "setup-gz-apt: GZ_VERSION is empty, nothing to do"
        exit 0
        ;;
    jazzy:harmonic)
        echo "setup-gz-apt: Jazzy ships Harmonic in the ROS repo, nothing to do"
        exit 0
        ;;
    humble:harmonic)
        ;;
    *)
        echo "setup-gz-apt: unsupported ROS_DISTRO=$ROS_DISTRO GZ_VERSION=$GZ_VERSION" >&2
        echo "setup-gz-apt: supported: humble+harmonic, jazzy+harmonic, or an empty GZ_VERSION" >&2
        exit 1
        ;;
esac

if [ ! -s "$ROSDEP_FILE" ]; then
    echo "setup-gz-apt: $ROSDEP_FILE is missing or empty" >&2
    exit 1
fi

export DEBIAN_FRONTEND=noninteractive

# curl is not part of every ros base image
if ! command -v curl > /dev/null; then
    apt-get update
    apt-get install -y --no-install-recommends curl ca-certificates
fi

# OSRF repo, as in https://gazebosim.org/docs/harmonic/install_ubuntu
# The key is already in binary keyring format, so no gpg --dearmor is needed.
. /etc/os-release
curl -fsSL "$OSRF_KEY_URL" -o "$OSRF_KEYRING"
echo "deb [arch=$(dpkg --print-architecture) signed-by=$OSRF_KEYRING]" \
    "http://packages.osrfoundation.org/gazebo/ubuntu-stable $VERSION_CODENAME main" \
    > "$OSRF_LIST"

# rosdep reads its sources in alphabetical order and the first definition of a key wins,
# so 00-* overrides both 01-ad_r1m.list and 20-default.list
echo "yaml file://$ROSDEP_FILE" > "$ROSDEP_LIST"

# Refresh the package lists so the OSRF packages can be installed right away
apt-get update

echo "setup-gz-apt: OSRF repo added ($OSRF_LIST), rosdep overrides registered ($ROSDEP_LIST)"
