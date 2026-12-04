"""RViz for the simulation (use_sim_time). Also used by the `rviz` compose service."""

import os

from ad_r1m_gazebo import compat
from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, OpaqueFunction
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node


def launch_setup(context, *args, **kwargs):
    default = os.path.join(get_package_share_directory('ad_r1m_gazebo'), 'config', 'sim.rviz')
    rviz_config = compat.resolve_file(LaunchConfiguration('rviz_config').perform(context), default)
    namespace = compat.normalize_namespace(LaunchConfiguration('namespace').perform(context))
    return [Node(
        package='rviz2',
        executable='rviz2',
        namespace=namespace,
        output='screen',
        arguments=['-d', rviz_config],
        parameters=[{'use_sim_time': True}],
    )]


def generate_launch_description():
    return LaunchDescription([
        DeclareLaunchArgument('rviz_config', default_value='',
                              description='Path or <package>/<file> (default: config/sim.rviz)'),
        DeclareLaunchArgument('namespace', default_value=''),
        OpaqueFunction(function=launch_setup),
    ])
