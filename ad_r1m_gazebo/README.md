# AD-R1M Gazebo Simulation

This package sets up a simulation environment with AD-R1M mobile robot platform using Gazebo Harmonic.

You can run it using Docker (**Recommended**) or directly on the host.

Docker setup is recommended as it provides an easy way to setup and start different use cases of the simulation (presets, similarly to the Docker compose system on the real AD-R1M robot: SLAM, AMCL, navigation, etc.) via `sim.sh` script.

- [Quick start (Docker)](#quick-start-docker)
- [Presets and options](#presets-and-options)
- [Adding layers to a running simulation](#adding-layers-to-a-running-simulation)
- [Configuration](#configuration)
- [Setting up simulation worlds](#setting-up-simulation-worlds)
- [Worlds](#worlds)
- [Topics](#topics)
- [cuVSLAM with the Orin](#cuvslam-with-the-orin)
- [Middleware (RMW)](#middleware-rmw)
- [Dev mode: run your working copy](#dev-mode-run-your-working-copy)
- [Jazzy](#jazzy)
- [Without Docker](#without-docker)


## Quick start (Docker)

Building the simulation image with a ROS2 Humble (default) + Gazebo Harmonic and starting it:
```bash
cd ad-r1m-ros2/ad_r1m_gazebo/docker
./sim.sh doctor # Checking if system meets minimum requirements
./sim.sh image # Builds ad-r1m-sim:humble (once, takes ~15-30 min)
./sim.sh up sim # Starting default Gazebo world, RViz and teleop window
```

To stop the processes started in the current terminal press Ctrl+C or run `./sim.sh down` in a new terminal to stop everything.

Drive the robot in the teleop window using (`i` forward, `j`/`l` turn, `k` stop).
To add a layer to the running simulation (same world), in a second terminal run:
```bash
# Adding SLAM and Nav2 to the previous ./sim.sh up sim
./sim.sh add nav_slam
```

To start a complete use case in one go, for the same SLAM + Nav2 example, you can just run:
```bash
./sim.sh up nav_slam
```

Refer to [Jazzy docker setup](#jazzy) (if you want to use the AD-R1M Gazebo simulation under ROS2 Jazzy) and to [Adding layers](#adding-layers-to-a-running-simulation) for a detailed guide on how to use the AD-R1M simulation environment.

## Presets and options

AD-R1M Gazebo has presets intended to start and run every necessary node (Gazebo, robot_state_publisher, bridge, controllers, EKF, SLAM, etc.).        
If nothing runs, you can use `up <preset>` to start everything that the `<preset>` needs.
For example, to use the SLAM preset, run `./sim.sh up slam`. This will also start all the required nodes and services (Gazebo, bridges, controllers, EKF, robot_state_publisher etc.) for SLAM to work.
If a simulation is already running, you can add layers on top of it using `add`.
```bash
# Starting everything up to SLAM
./sim.sh up slam
# Starting navigation after Gazebo and SLAM are already running
./sim.sh add nav
```
To stop the simulation and all running containers:
```bash
./sim.sh down
```
> **_NOTE:_**  Only one simulation runs at a time. While one is running, `up` refuses to start and suggests to use `add` or `down` as options of `./sim.sh`.

| `./sim.sh up ...` | Adds | Use it for |
|---|---|---|
| `sim` | - | driving around, checking sensors |
| `dead_reckoning` | static `map -> odom`, empty map (the robot's `loc_blind`) | odometry only |
| `amcl` | map server + AMCL on `ros_data/maps/<world>.yaml` | localization on a known map |
| `slam` | slam_toolbox | building a map |
| `nav_dead_reckoning` | dead_reckoning + Nav2 | navigation without a map |
| `nav_amcl` | amcl + Nav2 | navigation on a known map |
| `nav_slam` | slam + Nav2 | exploring and navigating |
| `hil` | Madgwick filter + HIL controller window | IMU hardware-in-the-loop (real IMU turns the sim robot) |
| `cuvslam_sim` | RealSense D435i robot instead of the base robot | can run together with cuVSLAM (which runs on Jetson AGX Orin) |

By default the Gazebo GUI, RViz and a teleop window open.

| Option | Meaning |
|---|---|
| `--world W` | world name (`./sim.sh worlds list`), or a Fuel world URL. Default `empty` (`depot` for `cuvslam_sim`) |
| `--distro humble\|jazzy` | ROS distro of the image (default `humble`, like the robot) |
| `--rmw R` | `rmw_zenoh_cpp` (default), `rmw_fastrtps_cpp`, `rmw_cyclonedds_cpp` (see [Networking](#middleware-rmw)) |
| `--headless` | no windows at all; sensors render without a display |
| `--no-gui` / `--no-teleop` | skip the Gazebo GUI + RViz / the teleop window |
| `--dev` | run your working copy of the repo (see [Dev mode](#dev-mode-run-your-working-copy)) |
| `--gpu auto\|wsl\|nvidia\|dri\|none` | GPU setup (auto-detected) |
| `--map M` | `amcl`, `nav_amcl`: map name in ros_data/maps/ (without .yaml), a path inside ros_data (maps/saved/lab.yaml), or any map .yaml on your PC (copied into ros_data/maps/ with its image). Default is ros_data/maps/<world>.yaml |
| `--initial-pose x,y,yaw` | `amcl`, `nav_amcl`: AMCL start pose in the map frame (default `0,0,0`) |
| `-d` | run in the background: then `./sim.sh logs [service]`, `./sim.sh down` |
| `--dry-run` | print the docker compose command instead of running it |
| `--profiles a,b` | start these compose profiles instead of a preset (advanced) |

Other commands:
- `./sim.sh add <layer>` (next section)
- `./sim.sh stop <layer>` (next section)
- `./sim.sh shell` (a ROS shell next to the simulation)
- `./sim.sh teleop` (keyboard teleop in your terminal),
- `./sim.sh save-map [name]`
- `./sim.sh ps`
- `./sim.sh config <preset>` (show what would start),
- `./sim.sh help`.

## Adding layers to a running simulation

Start the simulation once, then add localization, SLAM or Nav2 to it from other terminals the way AD-R1M's compose setup adds `nav` or `loc_amcl` on top of its base services:

| `./sim.sh add ...` | Starts |
|---|---|
| `dead_reckoning` | static `map -> odom` and an empty map |
| `amcl` | map server + AMCL (`--map`, `--initial-pose` as for `up`) |
| `slam` | slam_toolbox |
| `nav` | Nav2 only: it needs one of the three above for `map -> odom` |
| `nav_dead_reckoning`, `nav_amcl`, `nav_slam` | the source and Nav2 together |
| `hil` | IMU hardware-in-the-loop (Madgwick + HIL controller window) |

Ctrl+C in a layer's terminal stops only that layer; the simulation keeps running. With `-d` the layer runs in the background instead (its output goes to `./sim.sh logs`); stop it with `./sim.sh stop <layer>`.

`add` takes the world, ROS distro, middleware and the other settings from the running simulation, so you don't repeat them (there is no `--world` or `--distro` for `add`).

## Configuration

- `docker/ros_data/` holds the robot's configuration, used by all containers: `ekf.yaml`, `twist_mux.yaml`, `navigation_params.yaml`, `mapper_params_online_async.yaml`, the AMCL maps in `maps/` and your worlds in `worlds.yaml`. Saved maps go to `maps/saved/`, logs to `log/`. Edit a file and restart the simulation: no rebuild needed.
- `docker/sim.env` holds the settings: ROS distro, middleware, `ROS_DOMAIN_ID`, zenoh router port. Variables set in your shell win over it.
- The repository's code (launch files, URDF/xacro, the package configs) is copied into the image when it is built. After changing it, run `./sim.sh image` again (only the last step reruns), or use [dev mode](#dev-mode-run-your-working-copy).

## Setting up simulation worlds

- `factory` and `aws_office` use third-party models: download them once with `./sim.sh worlds fetch <world>`
- `depot` downloads itself on first start
- `empty` and `obstacles` don't need fetching

Example:
```bash
./sim.sh worlds fetch factory # Fetching is required only once per world, not at every run
./sim.sh up sim --world factory # terminal 1: Gazebo, robot, EKF, GUI, RViz, teleop
./sim.sh add amcl # terminal 2: map server + AMCL (map: ros_data/maps/factory.yaml)
./sim.sh add nav # terminal 3: Nav2
```

## Worlds

```bash
./sim.sh worlds list                  # all worlds and whether they are ready
./sim.sh worlds fetch factory         # download what a world needs (once)
./sim.sh up nav_amcl --world factory
```

| World | Notes |
|---|---|
| `empty` | default; flat floor and a small room |
| `obstacles` | cones and barrels ([vendored models](THIRD_PARTY_ASSETS.md)) |
| `depot` | textured warehouse from Gazebo Fuel (downloaded on first run, ~100 MB); best for cuVSLAM. Its walls and crates have no collisions: the sensors see them, the robot drives through them |
| `factory` | converted from the old Classic world, props made static|
| `aws_office` | converted from the old Classic world|

**Using your own world:**
```bash
./sim.sh worlds import ~/my_lab.sdf --spawn 1.0,0.5,0,1.57 # Harmonic or Classic world
./sim.sh worlds import ~/old.world --models ~/old_models # with its models folder
./sim.sh worlds import "https://fuel.gazebosim.org/1.0/OpenRobotics/worlds/Tugbot depot"
./sim.sh up slam --world my_lab
```

Use `--static-props` if a converted world runs very slowly. Browse worlds and models at
<https://app.gazebosim.org>. `./sim.sh worlds check <world>` explains what is wrong with a world that doesn't work.

Available `./sim.sh worlds` commands. You can also run without Docker: `ros2 run ad_r1m_gazebo sim_worlds.py --data-dir <folder> ...`:

| Command | What it does |
|---|---|
| `list` | registered worlds and whether they are ready |
| `check <world>` | checks missing models |
| `fetch <world>\|all` | downloads Fuel models into the gz cache, and the third-party model sets into `<folder>/assets/`, converted for Harmonic |     
| `import <file\|fuel-url>` | copies the world to `ros_data/worlds/<name>/`, converts Gazebo Classic content, adds the systems the robot's sensors need if they are missing, validates it, and registers it in `ros_data/worlds.yaml` |
| `remove <name>`, `paths` | unregister an imported world; print the model search path |

**Building a map for AMCL**
`./sim.sh up slam --world my_lab`, drive around, `./sim.sh save-map my_lab`,
then move `ros_data/maps/saved/my_lab.{yaml,pgm}` to `ros_data/maps/`. AMCL finds maps by world name. The map starts where the robot spawned, so AMCL's initial pose is (0, 0, 0) (override with `--initial-pose x,y,yaw`).


## Topics

The main topics, and the preset or layer that brings them. Every preset starts the simulated robot, so its topics are always there. `ros2 topic list` in `./sim.sh shell` shows all of them.

| Topic | What it is | Preset / layer |
|---|---|---|
| `/scan` | laser scan from the ToF camera (75°, 0.3-5 m) | every preset |
| `/imu` | IMU (ADIS16470) | every preset |
| `/cam1/image`, `/cam1/depth_image`, `/cam1/point_cloud`, `/cam1/camera_info` | ToF camera | every preset |
| `/odometry/filtered` | robot odometry (EKF: wheels + IMU) | every preset |
| `/tf`, `/tf_static`, `/joint_states`, `/clock` | transforms, wheel joints, simulation time | every preset |
| `/cmd_vel_joy`, `/cmd_vel_hil`, `/cmd_vel_keyboard`, `/cmd_vel` | velocity commands the robot obeys, highest priority first (joystick, HIL, keyboard teleop, Nav2) | every preset (listens) |
| `/map` | the map | `dead_reckoning` (empty map), `amcl`, `slam` and their `nav_*` versions |
| `/amcl_pose`, `/particle_cloud` | AMCL's pose estimate | `amcl`, `nav_amcl` |
| `/goal_pose`, `/plan`, `/cmd_vel` | navigation goal (RViz "2D Goal Pose"), planned path, Nav2's commands | `nav` and the `nav_*` presets |
| `/madgwick/imu`, `/cmd_vel_hil` | filtered real IMU, HIL commands | `hil` |
| `/camera/infra1/*`, `/camera/infra2/*`, `/camera/imu` | RealSense IR images and IMU, for cuVSLAM | `cuvslam_sim` |


## cuVSLAM with the Orin

cuVSLAM runs on the Orin; the PC only simulates the robot with the RealSense camera. The sim
publishes the topics `vslam_single_realsense.launch.py` subscribes to (`/camera/infra1/*`,
`/camera/infra2/*`, `/camera/imu`).

1. Network: same RMW and `ROS_DOMAIN_ID` on both machines. With zenoh (the default), connect the
   routers: `./sim.sh zenoh-config`, add the Orin's router (for example `"tcp/192.168.1.20:7447"`)
   to `connect.endpoints` in `ros_data/zenoh/router.json5`, and set
   `ZENOH_ROUTER_CONFIG=/ros_data/zenoh/router.json5` in `sim.env`. The Orin's Isaac ROS image runs Humble, so keep the sim on Humble too (zenoh across Humble and Jazzy is not expected to work).
2. PC: `./sim.sh up cuvslam_sim` (world `depot` is recommended).
3. Orin: start the Isaac ROS container, then
   `ros2 launch ad_r1m_perception_cuvslam vslam_single_realsense.launch.py`.

Without Docker: `ros2 launch ad_r1m_perception_cuvslam robot_realsense_sim.launch.py world:=depot` (`realsense_color:=true` / `realsense_depth:=true` add the color and depth cameras).

## Middleware (RMW)

The simulation uses zenoh (`rmw_zenoh_cpp`), like the robot. The image also has Fast DDS (`rmw_fastrtps_cpp`) and Cyclone DDS (`rmw_cyclonedds_cpp`). Choose per run with `--rmw`, or for
every run with `RMW_IMPLEMENTATION` in `sim.env`:

```bash
./sim.sh up sim --rmw rmw_cyclonedds_cpp
```

| | zenoh (default) | Fast DDS, Cyclone DDS |
|---|---|---|
| How nodes find each other | through a zenoh router; `sim.sh` starts one (service `zenoh_router`) | multicast discovery on the LAN, no router |       
| Keeps apart other robots on the LAN | its own router, `ROS_DOMAIN_ID=42` | `ROS_DOMAIN_ID=42` |
| Reaching another machine | connect the two routers | same `ROS_DOMAIN_ID` on both |

All containers of one simulation use the same RMW (`add` takes it from the running simulation).
Nodes on different RMWs don't see each other, so another machine you connect to must use the same one. Use `--rmw` with `up` only: it can't change a running simulation.


**Zenoh router: port and address:**
```bash
# sim.env (the defaults are rmw_zenoh's own)
ZENOH_ROUTER_IP=localhost   # where the simulation's nodes find the router
ZENOH_ROUTER_PORT=7447      # the router listens on it; the nodes connect to it
```

- Change the port if `./sim.sh up` reports that 7447 is taken.
- Change the IP only to use a zenoh router on another machine (`tcp/<IP>:<port>`). For the Orin, connect the two routers instead [(see cuVSLAM)](#cuvslam-with-the-orin)
- A machine that connects to this simulation's router uses its port:
  `tcp/<this PC's IP>:<ZENOH_ROUTER_PORT>`.


## Dev mode: run your working copy
```bash
./sim.sh image --dev       # dependency-only image ad-r1m-sim:humble-dev (once)
./sim.sh build             # colcon build of your repo inside the container
./sim.sh up slam --dev
```

Your repository is mounted in the containers. The `build/`, `install/` and `log/` folders live in Docker volumes (one set per distro), so no root-owned files end up in your repo. Thanks to `--symlink-install`, changes to launch, config, xacro and Python files only need a restart of
the simulation. If there are new files or C++ changes needed you need to `./sim.sh build` to build the workspace easily.


## Jazzy
If you wish to use AD-R1M simulation under Gazebo Harmonic + ROS2 Jazzy, build the Jazzy Docker image as follows:

```bash
./sim.sh image --distro jazzy
```
Using AD-R1M simulation under Jazzy distro (inside Docker) requires specifying `--distro jazzy` together with the desired preset: `./sim.sh up <preset> --distro jazzy`.

The `ros_data` files and presets are the same as in the Humble case.

**SLAM on Jazzy:** on Jazzy, slam_toolbox's node starts idle and has to be activated before it publishes `/map` (it is a ROS 2 *lifecycle node*). The simulation does this for you with `sim_slam.launch.py`, so the `slam` and `nav_slam` presets and `./sim.sh add slam` work exactly as on Humble. Without Docker, start SLAM with `ros2 launch ad_r1m_gazebo sim_slam.launch.py`, which works on both distros. `ad_r1m_navigation`'s `online_async_launch.py` only works on Humble: on Jazzy it leaves slam_toolbox idle, so there is no map and `./sim.sh save-map` fails.


## Without Docker
Needs ROS 2 with Gazebo Harmonic: Jazzy (`ros-jazzy-ros-gz`, `ros-jazzy-gz-ros2-control`), or
Humble with the OSRF `ros-humble-ros-gzharmonic` packages and `gz_ros2_control` built from source
with `GZ_VERSION=harmonic` ([docker/Dockerfile](docker/Dockerfile) shows every step).

```bash
colcon build --packages-up-to ad_r1m_gazebo
source install/setup.bash
ros2 launch ad_r1m_gazebo launch_sim.launch.py # Gazebo + RViz + teleop
ros2 launch ad_r1m_gazebo launch_sim.launch.py world:=obstacles
```

| Launch file | What it starts |
|---|---|
| `sim_bringup.launch.py` | the simulated robot: Gazebo, robot_state_publisher, spawn, ros_gz_bridge, joint_state_broadcaster + diff_drive_controller, twist_mux, EKF; optionally RViz and teleop |
| `launch_sim.launch.py` | `sim_bringup` with the Gazebo GUI, RViz and teleop on (the old all-in-one command) |
| `sim_navigation.launch.py` | `ad_r1m_navigation/navigation_launch.py` with `use_sim_time:=true` |
| `sim_slam.launch.py` | SLAM: `ad_r1m_navigation/online_async_launch.py` with `use_sim_time:=true`; on Jazzy it also activates slam_toolbox (see [Jazzy](#jazzy)) |
| `gz_gui.launch.py`, `rviz.launch.py`, `teleopt.launch.py` | the Gazebo GUI, RViz and the teleop window on their own (used by the Docker services) |  

Run `ros2 launch ad_r1m_gazebo sim_bringup.launch.py --show-args` to list all arguments:
| Argument | Default | Meaning |
|---|---|---|
| `world` | `empty` | registry name, path to an `.sdf` file, or a Fuel URL |
| `config_dir` | `''` | folder whose `ekf.yaml`, `twist_mux.yaml`, `gz_bridge.yaml`, `controllers.yaml`, `worlds.yaml` replace the package defaults (`/ros_data` in Docker) |
| `namespace` | `''` | robot namespace (`/` = none) |
| `robot_xacro`, `xacro_args` | `urdf/ad_r1m_sim.urdf.xacro`, `''` | robot model (the RealSense robot passes its own) |
| `x`, `y`, `z`, `yaw` | from the registry | spawn pose |
| `gui` | `true` | Gazebo GUI. Using `false` runs only the server |
| `headless_rendering` | `false` | render sensors without a display (EGL) |
| `rviz`, `rviz_config` | `true`, `config/sim.rviz` | RViz |
| `teleop` | `false` | keyboard teleop window (xterm) |
| `sensor_fusion` | `true` | EKF (`odom -> base_link`) |
| `ekf_config`, `twist_mux_config`, `controllers_config`, `bridge_config` | package defaults | explicit config files |
| `extra_bridge_config` | `''` | second bridge, e.g. for extra sensors |
| `extra_resource_paths` | `''` | extra model folders for `GZ_SIM_RESOURCE_PATH` |

Example:
```bash
# Fetching simulation world
ros2 run ad_r1m_gazebo sim_worlds.py --data-dir ~/sim_data fetch factory

# Starting simulation with factory as world, specifying the directory for custom configs and starting keyboard teleop
ros2 launch ad_r1m_gazebo sim_bringup.launch.py world:=factory config_dir:=$HOME/sim_data teleop:=true

# Starting AMCL localization inside factory_map and setting initial 2D pose
ros2 launch ad_r1m_navigation localization_launch.py use_sim_time:=true \
  map:=$(ros2 pkg prefix ad_r1m_navigation)/share/ad_r1m_navigation/maps/factory_map.yaml \
  initial_pose_x:=0.0 initial_pose_y:=0.0

# Starting Navigation
ros2 launch ad_r1m_gazebo sim_navigation.launch.py \
  params_file:=$(ros2 pkg prefix ad_r1m_navigation)/share/ad_r1m_navigation/config/nav2_params_sim_worlds.yaml #


# Alternatively to the AMCL, you can use SLAM toolbox (works on Humble and Jazzy)
ros2 launch ad_r1m_gazebo sim_slam.launch.py
```