#!/bin/bash
# Entrypoint of the AD-R1M simulation image: set up the ROS environment, then run the command.
set -e

source /opt/ad_r1m_sim/setup.bash

exec "$@"
