"""
AD-R1M simulation bringup (Gazebo Harmonic).

Starts everything the simulated robot needs to drive and localize itself:
  1. Gazebo server (+ GUI unless gui:=false) with the selected world
  2. robot_state_publisher          (URDF -> TF + robot_description)
  3. spawn of the robot in Gazebo
  4. ros_gz_bridge                  (/clock and the sensors, config/gz_bridge.yaml)
  5. joint_state_broadcaster + diff_drive_controller (gz_ros2_control)
  6. twist_mux                      (teleop / nav / hil -> diff_drive_controller)
  7. robot_localization EKF         (odom -> base_link), unless sensor_fusion:=false
  8. RViz and a teleop window, if enabled

Localization, SLAM and Nav2 are started separately with the ad_r1m_navigation launch files and
use_sim_time:=true, exactly like on the real robot.

Configs: if config_dir is set (/ros_data in Docker), ekf.yaml, twist_mux.yaml, gz_bridge.yaml,
controllers.yaml and worlds.yaml found there replace the package defaults.
"""

import os

from ad_r1m_gazebo import compat, worlds
from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import (DeclareLaunchArgument, IncludeLaunchDescription, LogInfo,
                            OpaqueFunction, RegisterEventHandler, SetEnvironmentVariable)
from launch.event_handlers import OnProcessExit
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import Command, LaunchConfiguration
from launch_ros.actions import Node
from launch_ros.parameter_descriptions import ParameterValue

ARGUMENTS = [
    ('world', 'empty', 'Registry name (config/worlds.yaml), path to an .sdf file, or Fuel URL'),
    ('config_dir', '', 'Folder whose ekf.yaml, twist_mux.yaml, gz_bridge.yaml, controllers.yaml '
                       'and worlds.yaml override the package defaults (/ros_data in Docker)'),
    ('namespace', '', 'Robot namespace ("/" means none)'),
    ('robot_name', 'ad_r1m', 'Name of the robot entity in Gazebo'),
    ('robot_xacro', '', 'Robot xacro (default: ad_r1m_gazebo/urdf/ad_r1m_sim.urdf.xacro)'),
    ('xacro_args', '', 'Extra xacro arguments, e.g. "foo:=1 bar:=2"'),
    ('x', '', 'Spawn x (empty: from the world registry)'),
    ('y', '', 'Spawn y (empty: from the world registry)'),
    ('z', '', 'Spawn z (empty: from the world registry)'),
    ('yaw', '', 'Spawn yaw (empty: from the world registry)'),
    ('gui', 'true', 'Start the Gazebo GUI; false runs the server only (gz sim -s)'),
    ('headless_rendering', 'false', 'Render sensors with EGL, without a display'),
    ('gz_verbosity', '3', 'gz sim verbosity, 0-4'),
    ('rviz', 'true', 'Start RViz'),
    ('rviz_config', '', 'RViz config: path or <package>/<file> (default: config/sim.rviz)'),
    ('teleop', 'false', 'Open a keyboard teleop window (xterm)'),
    ('sensor_fusion', 'true', 'Start the EKF (odom -> base_link)'),
    ('ekf_config', '', 'EKF params (default: config_dir/ekf.yaml, then ad_r1m_control)'),
    ('twist_mux_config', '', 'twist_mux params (default: config_dir/twist_mux.yaml, then '
                             'config/twist_mux_sim.yaml)'),
    ('controllers_config', '', 'ros2_control params (default: config_dir/controllers.yaml, then '
                               'ad_r1m_control)'),
    ('bridge_config', '', 'ros_gz_bridge config (default: config_dir/gz_bridge.yaml, then '
                          'config/gz_bridge.yaml)'),
    ('extra_bridge_config', '', 'Second ros_gz_bridge config, e.g. for extra sensors'),
    ('extra_resource_paths', '', 'Extra folders for GZ_SIM_RESOURCE_PATH (":"-separated)'),
]


def _is_true(value):
    return value.strip().lower() in ('1', 'true', 'yes', 'on')


def launch_setup(context, *args, **kwargs):
    arg = {name: LaunchConfiguration(name).perform(context) for name, _, _ in ARGUMENTS}

    share = get_package_share_directory('ad_r1m_gazebo')
    control_share = get_package_share_directory('ad_r1m_control')
    config_dir = os.path.expanduser(arg['config_dir'])
    namespace = compat.normalize_namespace(arg['namespace'])
    ns_prefix = f'/{namespace}' if namespace else ''

    # -- World, spawn pose, Gazebo environment --
    world = worlds.resolve_world(arg['world'], config_dir)
    spawn = dict(world.spawn)
    for key, launch_arg in (('x', 'x'), ('y', 'y'), ('z', 'z'), ('Y', 'yaw')):
        if arg[launch_arg]:
            spawn[key] = float(arg[launch_arg])

    resource_paths = worlds.resource_paths(config_dir, arg['extra_resource_paths'])
    errors = worlds.load_errors(world, resource_paths)
    if errors:
        # Gazebo would fail anyway, with one error per unresolved mesh; stop here with the fix
        raise RuntimeError('\n'.join(errors))
    actions = [
        LogInfo(msg=f'World "{world.name}": {world.uri}'),
        SetEnvironmentVariable('GZ_SIM_RESOURCE_PATH', os.pathsep.join(resource_paths)),
        SetEnvironmentVariable(
            'GZ_SIM_SERVER_CONFIG_PATH',
            os.environ.get('GZ_SIM_SERVER_CONFIG_PATH',
                           os.path.join(share, 'config', 'gz_server.config'))),
    ]
    actions += [LogInfo(msg=f'[world check] {warning}')
                for warning in worlds.check_world(world, resource_paths)]

    gz_args = ['-r', '-v', arg['gz_verbosity']]
    if not _is_true(arg['gui']):
        gz_args.append('-s')
    if _is_true(arg['headless_rendering']):
        gz_args.append('--headless-rendering')
    gz_args.append(world.uri)
    actions.append(IncludeLaunchDescription(
        PythonLaunchDescriptionSource(os.path.join(
            get_package_share_directory('ros_gz_sim'), 'launch', 'gz_sim.launch.py')),
        launch_arguments={'gz_args': ' '.join(gz_args), 'on_exit_shutdown': 'true'}.items(),
    ))

    # -- Robot description --
    robot_xacro = compat.resolve_file(
        arg['robot_xacro'], os.path.join(share, 'urdf', 'ad_r1m_sim.urdf.xacro'))
    controllers = compat.resolve_file(
        arg['controllers_config'],
        compat.config_file(config_dir, 'controllers.yaml',
                           os.path.join(control_share, 'config', 'controllers.yaml')))
    # ParameterValue(..., value_type=str) stops launch from yaml-parsing the URDF (breaks Humble)
    robot_description = ParameterValue(Command([
        'xacro ', robot_xacro,
        ' robot_namespace:=', namespace,
        ' controllers_file:=', controllers,
        ' ', arg['xacro_args'],
    ]), value_type=str)

    actions.append(Node(
        package='robot_state_publisher',
        executable='robot_state_publisher',
        namespace=namespace,
        output='screen',
        parameters=[{'robot_description': robot_description, 'use_sim_time': True}],
    ))

    spawn_entity = Node(
        package='ros_gz_sim',
        executable='create',
        output='screen',
        arguments=['-topic', f'{ns_prefix}/robot_description', '-name', arg['robot_name'],
                   '-x', str(spawn['x']), '-y', str(spawn['y']), '-z', str(spawn['z']),
                   '-R', str(spawn['R']), '-P', str(spawn['P']), '-Y', str(spawn['Y'])],
    )
    actions.append(spawn_entity)

    # -- Bridges --
    bridge_config = compat.resolve_file(
        arg['bridge_config'],
        compat.config_file(config_dir, 'gz_bridge.yaml',
                           os.path.join(share, 'config', 'gz_bridge.yaml')))
    actions.append(Node(
        package='ros_gz_bridge',
        executable='parameter_bridge',
        name='gz_bridge',
        namespace=namespace,
        output='screen',
        parameters=[{'config_file': bridge_config, 'use_sim_time': True}],
    ))
    if arg['extra_bridge_config']:
        actions.append(Node(
            package='ros_gz_bridge',
            executable='parameter_bridge',
            name='gz_bridge_extra',
            namespace=namespace,
            output='screen',
            parameters=[{'config_file': compat.resolve_file(arg['extra_bridge_config'], ''),
                         'use_sim_time': True}],
        ))

    # -- Controllers: the controller manager only exists once the robot is spawned --
    # gz_ros2_control activates controllers inside the simulation step. While the first camera
    # frames render (RealSense, textured worlds) the step can stall longer than the spawner's
    # default 5 s switch timeout (wall clock): joint_state_broadcaster then stays inactive, there
    # is no /joint_states and the wheels have no TF. Hence the long --switch-timeout.
    spawners = [
        Node(
            package='controller_manager',
            executable='spawner',
            output='screen',
            arguments=[controller,
                       '--controller-manager', f'{ns_prefix}/controller_manager',
                       '--controller-manager-timeout', '120',
                       '--switch-timeout', '60'],
        )
        for controller in ('joint_state_broadcaster', 'diff_drive_controller')
    ]
    actions.append(RegisterEventHandler(OnProcessExit(target_action=spawn_entity,
                                                      on_exit=spawners)))

    # -- twist_mux --
    twist_mux_params = {'use_sim_time': True}
    if compat.uses_stamped_twist():
        twist_mux_params['use_stamped'] = True
    actions.append(Node(
        package='twist_mux',
        executable='twist_mux',
        name='twist_mux',
        namespace=namespace,
        output='screen',
        parameters=[
            compat.resolve_file(
                arg['twist_mux_config'],
                compat.config_file(config_dir, 'twist_mux.yaml',
                                   os.path.join(share, 'config', 'twist_mux_sim.yaml'))),
            twist_mux_params,
        ],
        remappings=[('cmd_vel_out', compat.diff_drive_cmd_vel_topic())],
    ))

    # -- EKF --
    if _is_true(arg['sensor_fusion']):
        actions.append(Node(
            package='robot_localization',
            executable='ekf_node',
            name='ekf_filter_node',
            namespace=namespace,
            output='screen',
            parameters=[
                compat.resolve_file(
                    arg['ekf_config'],
                    compat.config_file(config_dir, 'ekf.yaml',
                                       os.path.join(control_share, 'config', 'ekf.yaml'))),
                {'use_sim_time': True},
            ],
        ))

    # -- Optional UI --
    if _is_true(arg['rviz']):
        actions.append(IncludeLaunchDescription(
            PythonLaunchDescriptionSource(os.path.join(share, 'launch', 'rviz.launch.py')),
            launch_arguments={'rviz_config': arg['rviz_config'], 'namespace': namespace}.items(),
        ))
    if _is_true(arg['teleop']):
        actions.append(IncludeLaunchDescription(
            PythonLaunchDescriptionSource(os.path.join(share, 'launch', 'teleopt.launch.py')),
            launch_arguments={'namespace': namespace, 'use_sim_time': 'true'}.items(),
        ))

    return actions


def generate_launch_description():
    return LaunchDescription(
        [DeclareLaunchArgument(name, default_value=default, description=description)
         for name, default, description in ARGUMENTS]
        + [OpaqueFunction(function=launch_setup)])
