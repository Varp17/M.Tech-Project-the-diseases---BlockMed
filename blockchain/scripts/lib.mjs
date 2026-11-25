import fs from 'node:fs/promises'
import path from 'node:path'
import { createHash } from 'node:crypto'
import { fileURLToPath } from 'node:url'
import { dependency } from './dependencies.mjs'
const solc = dependency('solc')
const { ContractFactory, JsonRpcProvider, keccak256, getAddress } = dependency('ethers')

export const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
export const sourcePath = path.join(root, 'contracts', 'ModelRegistry.sol')
export const sha256 = bytes => createHash('sha256').update(bytes).digest('hex')

export async function compile() {
  const source = await fs.readFile(sourcePath, 'utf8')
  const input = { language: 'Solidity', sources: { 'ModelRegistry.sol': { content: source } }, settings: {
    optimizer: { enabled: true, runs: 200 }, evmVersion: 'shanghai',
    outputSelection: { '*': { '*': ['abi', 'evm.bytecode.object', 'evm.deployedBytecode.object'] } }
  } }
  const output = JSON.parse(solc.compile(JSON.stringify(input)))
  const errors = (output.errors || []).filter(error => error.severity === 'error')
  if (errors.length) throw new Error(errors.map(error => error.formattedMessage).join('\n'))
  const contract = output.contracts['ModelRegistry.sol'].ModelRegistry
  return { contract_name: 'ModelRegistry', compiler: solc.version(), evm_version: 'shanghai',
    source_sha256: sha256(Buffer.from(source)), abi: contract.abi,
    bytecode: `0x${contract.evm.bytecode.object}`, deployed_bytecode: `0x${contract.evm.deployedBytecode.object}` }
}

export async function deploy(signer, artifact) {
  const registry = await new ContractFactory(artifact.abi, artifact.bytecode, signer).deploy()
  await registry.waitForDeployment()
  return registry
}

export async function deploymentManifest(provider, registry, artifact) {
  const network = await provider.getNetwork()
  const address = await registry.getAddress()
  const receipt = await registry.deploymentTransaction().wait()
  const runtime = await provider.getCode(address)
  const genesis = await provider.getBlock(0)
  return {
    format_version: 1, network_type: 'local_development', real_funds: false,
    contract_name: 'ModelRegistry', chain_id: Number(network.chainId), address,
    deployment_transaction: receipt.hash, deployment_block: receipt.blockNumber,
    deployment_block_hash: receipt.blockHash, genesis_block_hash: genesis.hash,
    runtime_code_sha256: sha256(Buffer.from(runtime.slice(2), 'hex')),
    runtime_code_keccak256: keccak256(runtime), source_sha256: artifact.source_sha256,
    compiler: artifact.compiler, evm_version: artifact.evm_version, abi: artifact.abi,
    owner: await registry.owner(), generated_at: new Date().toISOString(),
    limitations: 'Local development EVM only. Validator metrics are assertions; no clinical accuracy, hospital identity or external consensus is verified.'
  }
}

export function argument(name, fallback) {
  const index = process.argv.indexOf(`--${name}`)
  if (index < 0) return fallback
  if (!process.argv[index + 1] || process.argv[index + 1].startsWith('--')) throw new Error(`Missing --${name} value`)
  return process.argv[index + 1]
}

export function localRpcUrl(value = 'http://127.0.0.1:8545') {
  const url = new URL(value)
  if (url.protocol !== 'http:' || !['127.0.0.1', '[::1]'].includes(url.hostname) || url.username || url.password || url.search || url.hash || url.pathname !== '/') {
    throw new Error('Only numeric loopback HTTP RPC URLs are allowed; no remote chain or credentials')
  }
  return url.href
}

export async function localProvider(url) {
  const provider = new JsonRpcProvider(localRpcUrl(url), undefined, { batchMaxCount: 1, pollingInterval: 50 })
  const chain = (await provider.getNetwork()).chainId
  if (![1337n, 31337n].includes(chain)) { provider.destroy(); throw new Error('Only development chain IDs 1337/31337 are allowed') }
  return provider
}

export async function readManifest(filename) {
  const data = JSON.parse(await fs.readFile(filename, 'utf8'))
  if (data.format_version !== 1 || data.network_type !== 'local_development' || data.real_funds !== false || ![1337, 31337].includes(data.chain_id)) throw new Error('Not a local development deployment manifest')
  data.address = getAddress(data.address)
  return data
}

export async function verifyManifest(provider, manifest) {
  const network = await provider.getNetwork()
  if (Number(network.chainId) !== manifest.chain_id) throw new Error('Chain ID mismatch')
  const genesis = await provider.getBlock(0)
  if (genesis.hash.toLowerCase() !== manifest.genesis_block_hash.toLowerCase()) throw new Error('Genesis hash mismatch; deployment belongs to another chain')
  const code = await provider.getCode(manifest.address)
  if (code === '0x' || sha256(Buffer.from(code.slice(2), 'hex')) !== manifest.runtime_code_sha256) throw new Error('Runtime code mismatch or absent contract')
  const source = await fs.readFile(sourcePath)
  if (sha256(source) !== manifest.source_sha256) throw new Error('Contract source has changed; recompile and redeploy')
  const receipt = await provider.getTransactionReceipt(manifest.deployment_transaction)
  if (!receipt || receipt.status !== 1 || receipt.contractAddress?.toLowerCase() !== manifest.address.toLowerCase() || receipt.blockHash.toLowerCase() !== manifest.deployment_block_hash.toLowerCase()) throw new Error('Deployment receipt mismatch')
}
