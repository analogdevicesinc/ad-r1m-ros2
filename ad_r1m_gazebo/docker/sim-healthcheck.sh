#!/bin/bash
# Docker healthcheck of the sim services (compose.yaml): healthy once the EKF publishes
# odometry/filtered, which means Gazebo, the robot spawn, the controllers and the EKF all run.
# Localization, SLAM and Nav2 wait for this before they start.

source /opt/ad_r1m_sim/setup.bash

namespace="${ROBOT_NAMESPACE#/}"
namespace="${namespace%/}"
topic="${namespace:+/${namespace}}/odometry/filtered"

exec timeout 8 ros2 topic echo --once "$topic" nav_msgs/msg/Odometry > /dev/null 2>&1
