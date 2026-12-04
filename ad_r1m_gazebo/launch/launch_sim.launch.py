"""
All-in-one simulation, as before: Gazebo with GUI, RViz and a teleop window.

Kept for existing docs and habits; it is sim_bringup.launch.py with the UI switched on.
For more options (headless, other robot, config folder) use sim_bringup.launch.py directly.
"""

import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, IncludeLaunchDescription
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration


def generate_launch_description():
    share = get_package_share_directory('ad_r1m_gazebo')
    return LaunchDescription([
        DeclareLaunchArgument('namespace', default_value='',
                              description='Namespace for the robot'),
        DeclareLaunchArgument('world', default_value='empty',
                              description='Registry name or path to world file'),
        IncludeLaunchDescription(
            PythonLaunchDescriptionSource(os.path.join(share, 'launch', 'sim_bringup.launch.py')),
            launch_arguments={
                'world': LaunchConfiguration('world'),
                'namespace': LaunchConfiguration('namespace'),
                'gui': 'true',
                'rviz': 'true',
                'teleop': 'true',
            }.items(),
        ),
    ])
