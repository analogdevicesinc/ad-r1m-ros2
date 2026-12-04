"""
HIL nodes only, on top of a simulation that is already running.

The simulation comes from sim_bringup.launch.py or the `sim` compose service. Starts:

  1. imu_filter_madgwick   (raw real IMU -> /madgwick/imu with orientation)
  2. imu_hil_controller    (P-control: real IMU yaw -> sim yaw, on twist_mux channel `hil`)

The sim's twist_mux config (ad_r1m_gazebo/config/twist_mux_sim.yaml) has the `hil` channel.
"""

from ad_r1m_gazebo import compat
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.substitutions import LaunchConfiguration, PathJoinSubstitution
from launch_ros.actions import Node
from launch_ros.substitutions import FindPackageShare


def generate_launch_description():
    config = PathJoinSubstitution([FindPackageShare('ad_r1m_examples'), 'imu_hil_demo', 'config'])
    imu_raw_topic = LaunchConfiguration('imu_raw_topic')

    # Subscribes: imu/data_raw (remapped to the real IMU)  ->  Publishes: /madgwick/imu
    madgwick = Node(
        package='imu_filter_madgwick',
        executable='imu_filter_madgwick_node',
        name='imu_filter_madgwick_node',
        output='screen',
        parameters=[PathJoinSubstitution([config, 'madgwick.yaml'])],
        remappings=[
            ('imu/data_raw', imu_raw_topic),
            ('imu/data', '/madgwick/imu'),
        ],
    )

    # Runs in its own xterm because it reads W/S/SPACE/Q from the keyboard
    hil_controller = Node(
        package='ad_r1m_examples',
        executable='imu_hil_controller.py',
        name='imu_hil_controller',
        output='screen',
        prefix='xterm -T "AD-R1M HIL controller" -e',
        parameters=[
            PathJoinSubstitution([config, 'hil_params.yaml']),
            {'use_sim_time': True, 'stamped': compat.uses_stamped_twist()},
        ],
    )

    return LaunchDescription([
        DeclareLaunchArgument('imu_raw_topic', default_value='/camera1/imu',
                              description='Raw IMU topic from the external sensor'),
        madgwick,
        hil_controller,
    ])
