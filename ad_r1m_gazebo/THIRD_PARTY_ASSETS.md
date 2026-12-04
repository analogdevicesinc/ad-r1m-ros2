# Third-Party Assets

The `ad_r1m_gazebo` package is licensed under Apache-2.0 (see [LICENSE](../LICENSE)), except for
the files listed below. These files are third-party works that keep their original license; they
are **not** covered by the Apache-2.0 license of this repository.


| Path | Upstream | Authors | License | Changes |
|---|---|---|---|---|
| [`models/construction_cone/`](models/construction_cone/) | [osrf/gazebo_models](https://github.com/osrf/gazebo_models/tree/master/construction_cone) | Cole Biesemeyer, Nate Koenig | [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/) | None |
| [`models/construction_barrel/`](models/construction_barrel/) | [osrf/gazebo_models](https://github.com/osrf/gazebo_models/tree/master/construction_barrel) | Cole Biesemeyer, Nate Koenig | [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/) | None |

## Construction Cone and Construction Barrel

- **Titles:** "Construction Cone", "Construction Barrel"
- **Authors:** Cole Biesemeyer, Nate Koenig (as listed in each model's `model.config`)
- **Source:** <https://github.com/osrf/gazebo_models>, commit
  `8163eb4b5e7e21985c6591d1c0bfb56468c0093f`
- **License:** Creative Commons Attribution 3.0 Unported (CC BY 3.0),
  <https://creativecommons.org/licenses/by/3.0/>
- **Changes:** none. All files are byte-identical to the upstream commit above. They are used
  unmodified in Gazebo Harmonic by [`worlds/obstacles.sdf`](worlds/obstacles.sdf).

Upstream copyright notice, reproduced from the `LICENSE` file of `osrf/gazebo_models`:

```text
Software License Agreement (Creative Commons Attribution 3.0 Unported)

Copyright 2012 Nathan Koenig

Licensed under the Creative Commons Attribution 3.0 Unported License
(the "License"); you may not use this file except in compliance with the
License.  You may obtain a copy of the License at

    http://creativecommons.org/licenses/by/3.0/

Unless required by applicable law or agreed to in writing, software
distributed under the License is distributed on an "AS IS" BASIS,
WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
See the License for the specific language governing permissions and
limitations under the License.
```

## Assets downloaded at runtime

The models used by the `factory` and `aws_office` worlds, and the `depot` model from Gazebo Fuel,
are not stored in this repository or in the Docker image. Users download them on their own machine
with `sim_worlds.py fetch <world>` (Docker: `./sim.sh worlds fetch <world>`), which also records
their sources and licences in `<data>/assets/SOURCES.md` and `<data>/assets/licenses/`. The
sources, pinned commits and licences are listed in
[config/classic_assets.yaml](config/classic_assets.yaml).
