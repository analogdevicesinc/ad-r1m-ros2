.. _gazebo-simulation-docker:

AD-R1M Gazebo Simulation with Docker
====================================

Run the AD-R1M Gazebo Harmonic simulation inside Docker on Linux or Windows. You can choose between multiple use cases such as: driving, dead reckoning, AMCL, SLAM, navigation, IMU hardware-in-the-loop
or the Intel\ |reg| RealSense\ |tm| robot for cuVSLAM. For more details regarding Docker container setup and how to use the AD-R1M Gazebo simulator inside Docker reffer to 
``ad_r1m_gazebo/README.md`` in the official AD-R1M repository: https://github.com/analogdevicesinc/ad-r1m-ros2.

.. contents:: Table of Contents
   :depth: 2
   :local:

Prerequisites
-------------

.. tab-set::

   .. tab-item:: Linux (Ubuntu 22.04+)

      Install Docker Engine and Buildx:

      .. code-block:: bash

         # Add Docker's official GPG key and repository
         sudo apt update
         sudo apt install -y ca-certificates curl
         sudo install -m 0755 -d /etc/apt/keyrings
         sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
         sudo chmod a+r /etc/apt/keyrings/docker.asc
         echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo $VERSION_CODENAME) stable" | sudo tee /etc/apt/sources.list.d/docker.list > /dev/null

         # Install Docker Engine, CLI, container runtime, Buildx, and Compose
         sudo apt update
         sudo apt install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin

         # Allow running Docker without sudo
         sudo usermod -aG docker $USER

      Log out and back in, then verify with ``docker buildx version``.

   .. tab-item:: Windows (WSL 2 + Ubuntu 22.04+)

      Windows 11 required for WSLg (auto GUI forwarding).

      1. Install WSL 2 from PowerShell as Administrator: ``wsl --install``
      2. Reboot, create a Linux user on first launch
      3. Enable systemd inside WSL:

         .. code-block:: bash

            sudo tee /etc/wsl.conf > /dev/null <<'EOF'
            [boot]
            systemd=true
            EOF

      4. From PowerShell: ``wsl --shutdown``, then reopen ``wsl``
      5. Install Docker Engine and Buildx:

         .. code-block:: bash

            # Add Docker's official GPG key and repository
            sudo apt update
            sudo apt install -y ca-certificates curl
            sudo install -m 0755 -d /etc/apt/keyrings
            sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
            sudo chmod a+r /etc/apt/keyrings/docker.asc
            echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo $VERSION_CODENAME) stable" | sudo tee /etc/apt/sources.list.d/docker.list > /dev/null

            # Install Docker Engine, CLI, container runtime, Buildx, and Compose
            sudo apt update
            sudo apt install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin

            # Allow running Docker without sudo
            sudo usermod -aG docker $USER

      6. Log out and back in, then verify: ``docker buildx version && echo $DISPLAY``

Get the image
-------------

The simulation has its own image, ``ad-r1m-sim``, built from
``ad_r1m_gazebo/docker/Dockerfile`` (separate from the robot images). Build it once:

.. code-block:: bash

   git clone https://github.com/analogdevicesinc/ad-r1m-ros2.git
   cd ad-r1m-ros2/ad_r1m_gazebo/docker
   ./sim.sh doctor # checks Docker, display and GPU
   ./sim.sh image # ad-r1m-sim:humble; add --distro jazzy for Jazzy image build

.. _docker-sim-run:

Run the simulation (Quick start)
---------------------------------

Pick a preset (sim, nav_amcl, nav_slam etc.). Each one starts everything it needs, including the simulated robot (Gazebo,
controllers, twist_mux, EKF), the Gazebo GUI, RViz and a teleop window. ``Ctrl-C`` stops
it.
Alternatively, you can run ``./sim.sh down`` to kill all simulation related containers

Bellow we show a complete set of commands that get you from starting a simulation inside a world to building a map and navigating inside it (this example is for the Jazzy image but the same commands apply for Humble ``--distro humble``).
1) Start plain simulation inside a world:

.. code-block:: bash

   ./sim.sh up sim --world depot --distro jazzy

.. figure:: /res/sim_up_sim_jazzy.gif
   :align: center
   :width: 80%

2) Start add SLAM as a new layer for the already started container:

.. code-block:: bash

   ./sim.sh add slam

.. figure:: /res/sim_add_slam_jazzy.gif
   :align: center
   :width: 80%

3) After building the map, save it (it saves as ``depot`` under ``ad_r1m_gazebo/docker/ros_data/maps/saved/``) and stop the container running SLAM:

.. code-block:: bash

   ./sim.sh save-map depot
   ./sim.sh stop slam

Start the AMCL using the previously built map (maps located in ``ad_r1m_gazebo/docker/ros_data/`` need the relative path to the ``.yaml`` file):

.. code-block:: bash

   ./sim.sh add amcl --map maps/saved/depot.yaml -d # -d: runs the container in detached mode

.. figure:: /res/sim_add_amcl_jazzy.gif
   :align: center
   :width: 80%

4) Start navigation:

.. code-block:: bash

   ./sim.sh add nav

.. figure:: /res/sim_add_nav_jazzy.gif
   :align: center
   :width: 80%

If you already have a map, steps (1)-(4) can be run using the ``up`` option with ``nav`` preset:

.. code-block:: bash

   ./sim.sh up nav --world depot --map maps/saved/depot.yaml --distro jazzy


Brief list of available presets: ``sim``, ``dead_reckoning``, ``amcl``, ``slam``, ``nav_dead_reckoning``, ``nav_amcl``,
``nav_slam``, ``hil`` and ``cuvslam_sim``. 

Useful options: ``--world <name>``, ``--distro jazzy``, ``--headless``, ``-d`` (detached), ``logs``, ``down``, ``help``.

To add localization, SLAM or Nav2 to a simulation that is already running, without restarting
it, use ``add`` in a second terminal. ``Ctrl-C`` there stops only that layer:

.. code-block:: bash

   ./sim.sh up sim --world factory          # terminal 1
   ./sim.sh add nav_amcl                    # terminal 2: AMCL + Nav2 on the running simulation

Available layers: ``dead_reckoning``, ``amcl``, ``slam``, ``nav``, ``nav_dead_reckoning``, ``nav_amcl``,
``nav_slam`` and ``hil``. Running ``./sim.sh stop <layer>`` stops the specified layer, while ``./sim.sh down`` stops everything.
While a simulation runs, ``./sim.sh up`` refuses to start a second simulation environment.


Configuration and worlds
------------------------

The configuration is in ``ad_r1m_gazebo/docker/ros_data`` (mounted at ``/ros_data``, similarly to the real AD-R1M): ``ekf.yaml``, ``twist_mux.yaml``, ``navigation_params.yaml``,
``mapper_params_online_async.yaml`` and the maps. Edit a the necessary configuration file and restart (no rebuild needed).

Using a custom world:

.. code-block:: bash

   ./sim.sh worlds list # Available worlds
   ./sim.sh worlds import ~/my_world.sdf # Add your own (Gazebo Classic worlds are converted)
   ./sim.sh up slam --world my_world # Running simulation using my_world

To run your working copy of the repository instead of the code in the image (no rebuild after
editing launch or config files): ``./sim.sh image --dev``, ``./sim.sh build``, then add ``--dev``
to ``./sim.sh up``.

See also
--------

* :ref:`ad-r1m-realsense-gazebo` — NVIDIA\ |reg| Jetson\ |tm| AGX Orin Gazebo simulation
  (requires :ref:`jetson-index`)

   .. figure:: ../how-to/jetson/figures/simulation_demo.gif
      :align: center
      :width: 80%

* `AD-R1M ROS2 Documentation <https://analogdevicesinc.github.io/ad-r1m-ros2/>`__
* `AD-R1M ROS2 GitHub Repository <https://github.com/analogdevicesinc/ad-r1m-ros2>`__
      