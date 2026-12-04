"""
Gazebo GUI only (gz sim -g), connecting to a server started elsewhere.

Used by the `gz_gui` compose service. The GUI loads meshes itself, so it needs the same
GZ_SIM_RESOURCE_PATH as the server; this launch file computes it the same way
sim_bringup.launch.py does.
"""

import os

from ad_r1m_gazebo import worlds
from launch import LaunchDescription
from launch.actions import (DeclareLaunchArgument, EmitEvent, ExecuteProcess, OpaqueFunction,
                            RegisterEventHandler, SetEnvironmentVariable)
from launch.event_handlers import OnProcessExit
from launch.events import Shutdown
from launch.substitutions import LaunchConfiguration


def launch_setup(context, *args, **kwargs):
    config_dir = os.path.expanduser(LaunchConfiguration('config_dir').perform(context))
    extra = LaunchConfiguration('extra_resource_paths').perform(context)
    verbosity = LaunchConfiguration('gz_verbosity').perform(context)

    gui = ExecuteProcess(cmd=['gz', 'sim', '-g', '-v', verbosity], output='screen')
    return [
        SetEnvironmentVariable('GZ_SIM_RESOURCE_PATH',
                               os.pathsep.join(worlds.resource_paths(config_dir, extra))),
        gui,
        RegisterEventHandler(OnProcessExit(target_action=gui,
                                           on_exit=[EmitEvent(event=Shutdown())])),
    ]


def generate_launch_description():
    return LaunchDescription([
        DeclareLaunchArgument('config_dir', default_value=''),
        DeclareLaunchArgument('extra_resource_paths', default_value=''),
        DeclareLaunchArgument('gz_verbosity', default_value='3'),
        OpaqueFunction(function=launch_setup),
    ])
