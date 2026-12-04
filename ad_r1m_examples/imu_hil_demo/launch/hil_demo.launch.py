"""
Launch file for the AD-R1M IMU hardware-in-the-loop demo.

Brings up:
  1. The simulation (ad_r1m_gazebo/launch/sim_bringup.launch.py): Gazebo, robot_state_publisher,
     spawn, bridge, ros2_control, twist_mux (with the HIL channel at priority 45), EKF, RViz
  2. The HIL nodes (hil_nodes.launch.py): imu_filter_madgwick and imu_hil_controller
"""

from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, IncludeLaunchDescription
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration, PathJoinSubstitution
from launch_ros.substitutions import FindPackageShare


def generate_launch_description():
    sim = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(PathJoinSubstitution([
            FindPackageShare('ad_r1m_gazebo'), 'launch', 'sim_bringup.launch.py'])),
        launch_arguments={
            'world': LaunchConfiguration('world'),
            'rviz': LaunchConfiguration('use_rviz'),
        }.items(),
    )

    hil_nodes = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(PathJoinSubstitution([
            FindPackageShare('ad_r1m_examples'), 'imu_hil_demo', 'launch',
            'hil_nodes.launch.py'])),
        launch_arguments={'imu_raw_topic': LaunchConfiguration('imu_raw_topic')}.items(),
    )

    return LaunchDescription([
        DeclareLaunchArgument(
            'world',
            default_value='empty',
            description='World: registry name (empty, obstacles, depot, ...) or path to .sdf',
        ),
        DeclareLaunchArgument(
            'use_rviz',
            default_value='true',
            description='Launch RViz alongside the simulation',
        ),
        DeclareLaunchArgument(
            'imu_raw_topic',
            default_value='/camera1/imu',
            description='Raw IMU topic from the external sensor',
        ),
        sim,
        hil_nodes,
    ])
