"""
SLAM for the simulation: ad_r1m_navigation/launch/online_async_launch.py with use_sim_time:=true.

On Humble this is a plain pass-through. From Jazzy on, slam_toolbox's node is a lifecycle node:
started as a plain node, as that launch file does, it stays unconfigured (no /map, no
map -> odom). There the same node, with the same parameters, is started as a lifecycle node
and configured and activated, like slam_toolbox's own Jazzy launch files do.
See ad_r1m_gazebo/compat.py.
"""

import os

from ad_r1m_gazebo import compat
from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import (DeclareLaunchArgument, EmitEvent, IncludeLaunchDescription, LogInfo,
                            OpaqueFunction, RegisterEventHandler)
from launch.events import matches_action
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import LifecycleNode
from launch_ros.event_handlers import OnStateTransition
from launch_ros.events.lifecycle import ChangeState
from lifecycle_msgs.msg import Transition
from nav2_common.launch import RewrittenYaml


def launch_setup(context, *args, **kwargs):
    nav_share = get_package_share_directory('ad_r1m_navigation')
    params_file = compat.resolve_file(
        LaunchConfiguration('params_file').perform(context),
        os.path.join(nav_share, 'config', 'mapper_params_online_async.yaml'))
    namespace = compat.normalize_namespace(LaunchConfiguration('namespace').perform(context))

    if not compat.slam_toolbox_is_lifecycle():
        return [IncludeLaunchDescription(
            PythonLaunchDescriptionSource(
                os.path.join(nav_share, 'launch', 'online_async_launch.py')),
            launch_arguments={
                'params_file': params_file,
                'use_sim_time': 'true',
                'namespace': namespace,
            }.items(),
        )]

    # The parameters online_async_launch.py gives the node
    rewrites = {'use_sim_time': 'true'}
    if namespace:
        rewrites['odom_frame'] = f'{namespace}/odom'
        rewrites['base_frame'] = f'{namespace}/base_link'
    params = RewrittenYaml(source_file=params_file, root_key=namespace,
                           param_rewrites=rewrites, convert_types=True)
    slam = LifecycleNode(
        package='slam_toolbox',
        executable='async_slam_toolbox_node',
        name='slam_toolbox',
        namespace=namespace,
        output='screen',
        parameters=[params, {'use_lifecycle_manager': False}],
    )
    activate = RegisterEventHandler(OnStateTransition(
        target_lifecycle_node=slam,
        start_state='configuring',
        goal_state='inactive',
        entities=[EmitEvent(event=ChangeState(
            lifecycle_node_matcher=matches_action(slam),
            transition_id=Transition.TRANSITION_ACTIVATE))],
    ))
    configure = EmitEvent(event=ChangeState(
        lifecycle_node_matcher=matches_action(slam),
        transition_id=Transition.TRANSITION_CONFIGURE))
    return [
        LogInfo(msg=f'slam_toolbox is a lifecycle node on {compat.ROS_DISTRO}: '
                    'configuring and activating it'),
        slam, activate, configure,
    ]


def generate_launch_description():
    return LaunchDescription([
        DeclareLaunchArgument('params_file', default_value='',
                              description='slam_toolbox params (default: ad_r1m_navigation '
                                          'config/mapper_params_online_async.yaml)'),
        DeclareLaunchArgument('namespace', default_value=''),
        OpaqueFunction(function=launch_setup),
    ])
