"""
Nav2 for the simulation: ad_r1m_navigation/launch/navigation_launch.py with use_sim_time:=true.

On Humble this is a plain pass-through. On Jazzy the params file is adapted first (plugin names
"pkg/Class" -> "pkg::Class", stamped cmd_vel), so one navigation_params.yaml works on both.
See ad_r1m_gazebo/compat.py.
"""

import os

from ad_r1m_gazebo import compat
from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, IncludeLaunchDescription, LogInfo, OpaqueFunction
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration


def launch_setup(context, *args, **kwargs):
    nav_share = get_package_share_directory('ad_r1m_navigation')
    params_file = compat.resolve_file(
        LaunchConfiguration('params_file').perform(context),
        os.path.join(nav_share, 'config', 'nav2_params_sim.yaml'))
    adapted = compat.adapt_nav2_params(params_file)

    actions = []
    if adapted != params_file:
        actions.append(LogInfo(msg=f'Nav2 params adapted for {compat.ROS_DISTRO}: {adapted}'))
    actions.append(IncludeLaunchDescription(
        PythonLaunchDescriptionSource(os.path.join(nav_share, 'launch', 'navigation_launch.py')),
        launch_arguments={
            'params_file': adapted,
            'use_sim_time': 'true',
            'namespace': compat.normalize_namespace(
                LaunchConfiguration('namespace').perform(context)),
            'autostart': LaunchConfiguration('autostart'),
            'log_level': LaunchConfiguration('log_level'),
        }.items(),
    ))
    return actions


def generate_launch_description():
    return LaunchDescription([
        DeclareLaunchArgument('params_file', default_value='',
                              description='Nav2 params (default: ad_r1m_navigation '
                                          'config/nav2_params_sim.yaml)'),
        DeclareLaunchArgument('namespace', default_value=''),
        DeclareLaunchArgument('autostart', default_value='true'),
        DeclareLaunchArgument('log_level', default_value='info'),
        OpaqueFunction(function=launch_setup),
    ])
