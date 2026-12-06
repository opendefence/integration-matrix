allow_k8s_contexts(os.getenv('KUBE_CONTEXT', 'kind-opendefence-dev'))

# Zarf deploys all but the operator and the UI: the chart's hooks need Helm.
# The chart goes after the operator, as in zarf.yaml: MAS mounts a Secret the operator writes.
operator_files = ['manifests/operator/rbac.yaml', 'manifests/operator/deployment.yaml']
zarf = 'zarf dev deploy . --connected --values values/local-dev.yaml --components=-operator,-ui,'
local_resource(
    'package',
    zarf + '-matrix-stack',
    deps=['zarf.yaml', 'manifests', 'values'],
    ignore=operator_files + ['manifests/ui.yaml'],
)
local_resource(
    'matrix-stack',
    zarf + 'matrix-stack',
    deps=['zarf.yaml', 'helm-values', 'values'],
    resource_deps=['matrix-operator'],
)

operator = [obj for path in operator_files for obj in read_yaml_stream(path)]
k8s_yaml(encode_yaml_stream(operator))
docker_build('ghcr.io/opendefence/integration-matrix-operator', '.', only=['src', 'pyproject.toml', 'uv.lock'])
k8s_resource(
    'matrix-operator',
    # With the Deployment: the package makes the namespace
    # By namespace too: the Role in Kanidm's namespace has the name of the one here
    objects=[
        ':'.join([obj['metadata']['name'], obj['kind'].lower()] + [obj['metadata'][key] for key in ['namespace'] if key in obj['metadata']])
        for obj in operator if obj['kind'] != 'Deployment'
    ],
    resource_deps=['package'],
)

# Vite serves and hot-reloads the synced source instead of nginx
ui = read_yaml_stream('manifests/ui.yaml')
ui_container = ui[0]['spec']['template']['spec']['containers'][0]
ui_container['securityContext']['readOnlyRootFilesystem'] = False
ui_container['resources'] = {'requests': {'cpu': '100m', 'memory': '256Mi'}, 'limits': {'memory': '1Gi'}}
k8s_yaml(encode_yaml_stream(ui))
docker_build(
    'ghcr.io/opendefence/integration-matrix-ui',
    'ui',
    target='dev',
    live_update=[
        fall_back_on(['ui/package.json', 'ui/pnpm-lock.yaml']),
        sync('ui/src', '/app/src'),
        sync('ui/public', '/app/public'),
        sync('ui/vite.config.ts', '/app/vite.config.ts'),
    ],
)
k8s_resource('matrix-ui', resource_deps=['package'])
