import fs from 'node:fs/promises'
import path from 'node:path'
import { dependency } from './dependencies.mjs'
import { argument, compile, deploy, deploymentManifest, localProvider, root } from './lib.mjs'

const provider = await localProvider(argument('rpc', 'http://127.0.0.1:8545'))
const { parseEther } = dependency('ethers')
try {
  const artifact = await compile()
  const owner = await provider.getSigner(0)
  const registry = await deploy(owner, artifact)
  for (let index = 1; index <= 4; index++) {
    const signer = await provider.getSigner(index)
    await (await registry.connect(signer).registerHospital(false, { value: parseEther('2') })).wait()
    await (await registry.setValidator(await signer.getAddress(), true)).wait()
  }
  const manifest = await deploymentManifest(provider, registry, artifact)
  const output = path.resolve(argument('output', path.join(root, 'deployments', 'local.json')))
  await fs.mkdir(path.dirname(output), { recursive: true })
  // Do not silently replace a manifest pointing to another valid deployment.
  await fs.writeFile(output, JSON.stringify(manifest, null, 2) + '\n', { flag: 'wx' })
  console.log(`Local research registry deployed at ${manifest.address}; manifest ${output}. Four development validators assigned. No checkpoint or ML score has been submitted.`)
} finally { provider.destroy() }
