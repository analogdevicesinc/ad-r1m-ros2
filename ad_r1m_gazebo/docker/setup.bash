# Environment of the AD-R1M simulation image, sourced by /ros_entrypoint.sh and ~/.bashrc:
# ROS, then the underlay (packages built from source), then the workspace if it is built.
# (`if` rather than `[ ] && ...`: a false test as the last line would fail `set -e` callers.)

source "/opt/ros/${ROS_DISTRO}/setup.bash" --
if [ -f /opt/ad_r1m_underlay/install/setup.bash ]; then
    source /opt/ad_r1m_underlay/install/setup.bash --
fi
if [ -f /ros2_ws/install/setup.bash ]; then
    source /ros2_ws/install/setup.bash --
fi
