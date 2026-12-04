"""
Simulated AD-R1M with a RealSense D435i, for running cuVSLAM on the Orin (Gazebo Harmonic).

Runs on the PC: Gazebo, the robot with the RealSense (urdf/ad_r1m_realsense.urdf.xacro), its
bridges, the controllers, twist_mux, the EKF, RViz and a teleop window. It is
ad_r1m_gazebo/launch/sim_bringup.launch.py with the RealSense robot and an extra bridge.

cuVSLAM is NOT started here: on the Orin run
  ros2 launch ad_r1m_perception_cuvslam vslam_single_realsense.launch.py
which subscribes to /camera/infra1/*, /camera/infra2/* and /camera/imu published by this sim.

Visual SLAM needs texture: the default world is `depot` (PBR textures, from Gazebo Fuel).
"""

import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, IncludeLaunchDescription, OpaqueFunction
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration

PASS_THROUGH = ['config_dir', 'namespace', 'gui', 'headless_rendering', 'rviz', 'teleop',
                'sensor_fusion', 'x', 'y', 'z', 'yaw']


def launch_setup(context, *args, **kwargs):
    cuvslam_share = get_package_share_directory('ad_r1m_perception_cuvslam')
    gazebo_share = get_package_share_directory('ad_r1m_gazebo')

    def arg(name):
        return LaunchConfiguration(name).perform(context)

    # Old arguments (Gazebo Classic version of this file) still work:
    #   world_name:=<file>  and  local_models_path:=<dir>/models (worlds in <dir>/worlds)
    world = arg('world_name') or arg('world')
    local_models_path = os.path.expanduser(arg('local_models_path'))
    extra_paths = [p for p in (local_models_path, arg('extra_resource_paths')) if p]
    if local_models_path and arg('world_name') and not os.path.isabs(world):
        world = os.path.join(local_models_path.replace('/models', '/worlds'), world)

    xacro_args = (f'realsense_color:={arg("realsense_color")} '
                  f'realsense_depth:={arg("realsense_depth")}')

    launch_arguments = {name: arg(name) for name in PASS_THROUGH}
    launch_arguments.update({
        'world': world,
        'robot_xacro': os.path.join(cuvslam_share, 'urdf', 'ad_r1m_realsense.urdf.xacro'),
        'xacro_args': xacro_args,
        'extra_bridge_config': os.path.join(cuvslam_share, 'config', 'gz_bridge_realsense.yaml'),
        'rviz_config': arg('rviz_config') or os.path.join(cuvslam_share, 'config',
                                                          'realsense_sim.rviz'),
        'extra_resource_paths': os.pathsep.join(extra_paths),
    })
    return [IncludeLaunchDescription(
        PythonLaunchDescriptionSource(os.path.join(gazebo_share, 'launch',
                                                   'sim_bringup.launch.py')),
        launch_arguments=launch_arguments.items(),
    )]


def generate_launch_description():
    arguments = [
        ('world', 'depot', 'Registry name, .sdf path or Fuel URL (textured worlds work best)'),
        ('world_name', '', 'Old name for `world` (kept for existing commands)'),
        ('local_models_path', '', 'Old: extra models folder (world_name is in ../worlds)'),
        ('extra_resource_paths', '', 'Extra folders for GZ_SIM_RESOURCE_PATH'),
        ('config_dir', '', 'Folder with config overrides (/ros_data in Docker)'),
        ('namespace', '', 'Robot namespace'),
        ('gui', 'true', 'Start the Gazebo GUI'),
        ('headless_rendering', 'false', 'Render sensors without a display'),
        ('rviz', 'true', 'Start RViz'),
        ('rviz_config', '', 'RViz config (default: config/realsense_sim.rviz)'),
        ('teleop', 'true', 'Open a keyboard teleop window'),
        ('sensor_fusion', 'true', 'Start the EKF (odom -> base_link)'),
        ('realsense_color', 'false', 'Also simulate the color camera'),
        ('realsense_depth', 'false', 'Also simulate the depth camera'),
        ('x', '', 'Spawn x (empty: from the world registry)'),
        ('y', '', 'Spawn y'),
        ('z', '', 'Spawn z'),
        ('yaw', '', 'Spawn yaw'),
    ]
    return LaunchDescription(
        [DeclareLaunchArgument(n, default_value=d, description=t) for n, d, t in arguments]
        + [OpaqueFunction(function=launch_setup)])
