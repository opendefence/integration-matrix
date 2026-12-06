# integration-matrix

Matrix integration for the OpenDefence stack, as a Zarf package. It needs the [base](https://github.com/opendefence/base), [core](https://github.com/opendefence/core) and [integration-kanidm](https://github.com/opendefence/integration-kanidm) packages in the cluster: users sign in through Kanidm.

```sh
mise install
task up BASE_VERSION=<version> CORE_VERSION=<version>  # cluster, base, core, Kanidm, then this checkout
task up                                                # the same, on the base and core already installed
task build:deploy                                      # this checkout only
task dev                                               # this checkout only, with Tilt: redeploys on change
task down
```
