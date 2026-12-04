# IMU Hardware-in-the-Loop Demo

Control the AD-R1M robot's yaw in Gazebo simulation using a real IMU sensor.

A P-controller reads orientation from a physical IMU (via the Madgwick filter)
and sends angular velocity commands so the simulated robot tracks the real
sensor's yaw. Forward/backward motion is controlled via keyboard (W/S keys).

## Data flow

```
Real IMU --/imu/data_raw--> Madgwick --/imu/data--> HIL Controller --cmd_vel_hil--> twist_mux --> diff_drive
                                                         ^
                                              sim odom --'  (yaw feedback)
```

## Quick start with the simulation Docker setup

The easiest way: the `hil` preset of the simulation compose stack starts the simulation and the
HIL nodes in one command (see [ad_r1m_gazebo/README.md](../../ad_r1m_gazebo/README.md)):

```bash
cd <path-to>/ad-r1m-ros2/ad_r1m_gazebo/docker
./sim.sh image                      # once: build the ad-r1m-sim:humble image
./sim.sh up hil                     # sim + Madgwick + HIL controller (xterm window)
HIL_IMU_TOPIC=/my/imu ./sim.sh up hil   # if your IMU publishes elsewhere than /camera1/imu
```

The IMU source must be reachable from the PC on the same ROS network (same RMW, ROS_DOMAIN_ID
and, with zenoh, a connected router). See "Connecting to other machines" in that README.

## Dependencies (without Docker)

Gazebo Harmonic on Humble comes from the OSRF apt repository
(https://gazebosim.org/docs/harmonic/ros_installation), with the `gzharmonic` package names, and
`gz_ros2_control` has to be built from source with `GZ_VERSION=harmonic` (see
`ad_r1m_gazebo/docker/Dockerfile`, which does exactly this). The remaining packages:

```bash
sudo apt install \
    ros-humble-ros-gzharmonic \
    ros-humble-imu-filter-madgwick \
    ros-humble-robot-localization \
    ros-humble-twist-mux \
    ros-humble-controller-manager \
    ros-humble-diff-drive-controller \
    ros-humble-joint-state-broadcaster \
    ros-humble-robot-state-publisher \
    ros-humble-tf-transformations \
    ros-humble-rviz2 \
    ros-humble-xacro \
    xterm
```

On Jazzy, all of this is in the ROS apt repository (`ros-jazzy-ros-gz`, `ros-jazzy-gz-ros2-control`).

## Build

From the workspace root:

```bash
colcon build --packages-up-to ad_r1m_examples ad_r1m_gazebo
source install/setup.bash
```

## Run

```bash
ros2 launch ad_r1m_examples imu_hil_demo/launch/hil_demo.launch.py
```

To launch without RViz:

```bash
ros2 launch ad_r1m_examples imu_hil_demo/launch/hil_demo.launch.py use_rviz:=false
```

`hil_demo.launch.py` = the simulation (`ad_r1m_gazebo/launch/sim_bringup.launch.py`) +
`hil_nodes.launch.py` (Madgwick + HIL controller). If a simulation is already running, start only
the HIL part:

```bash
ros2 launch ad_r1m_examples imu_hil_demo/launch/hil_nodes.launch.py imu_raw_topic:=/camera1/imu
```

## Configuration

All parameters are in `config/`:

| File               | Description                                      |
|--------------------|--------------------------------------------------|
| hil_params.yaml    | IMU/odom topics, P-gain, speed, control rate     |
| madgwick.yaml      | Madgwick filter settings (gain, frequency, etc.) |

The EKF and twist_mux come from the simulation: `ad_r1m_control/config/ekf.yaml` and
`ad_r1m_gazebo/config/twist_mux_sim.yaml` (which has the `hil` channel, priority 45). With the
Docker setup, `ad_r1m_gazebo/docker/ros_data/ekf.yaml` and `twist_mux.yaml` override them.

## Controls

| Key   | Action            |
|-------|-------------------|
| W     | Nudge forward     |
| S     | Nudge backward    |
| SPACE | Stop              |
| Q     | Quit              |

Yaw is controlled automatically by the real IMU (no keyboard input needed for turning).

## Demo

<img src="docs/raw_hil_sim_vid.gif" alt="HIL Demo" width="800">

## Standalone Docker image (older setup)

The `sim.sh up hil` preset above replaces this. Build from the `imu_hil_demo/` directory:

```bash
cd <path-to>/ad-r1m-ros2/ad_r1m_examples/imu_hil_demo
docker build -t ad_r1m_hil_demo .
```

Allow X11 access from the container:

```bash
xhost +local:docker
```

Run with GUI support, host networking (for ROS topic access), and the
repository mounted as a volume:

```bash
docker run -it --rm \
    --net=host \
    --ipc=host \
    -e DISPLAY=$DISPLAY \
    -e XAUTHORITY=$XAUTHORITY \
    -v /tmp/.X11-unix:/tmp/.X11-unix \
    -v $XAUTHORITY:$XAUTHORITY:ro \
    -v <path-to>/ad-r1m-ros2:/ros2_ws/src/ad-r1m-ros2 \
    ad_r1m_hil_demo
```

Inside the container, build and launch:

```bash
colcon build --packages-select ad_r1m_description ad_r1m_control ad_r1m_gazebo ad_r1m_examples
source install/setup.bash
ros2 launch ad_r1m_examples hil_demo.launch.py
```
