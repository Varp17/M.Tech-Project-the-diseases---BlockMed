import fs from 'node:fs/promises'
import path from 'node:path'
import { dependency } from './dependencies.mjs'
import { argument, localProvider, readManifest, verifyManifest, root } from './lib.mjs'

const state = argument('state-hash')
const { Contract } = dependency('ethers')
if (!state || !/^(?:0x)?[a-fA-F0-9]{64}$/.test(state)) throw new Error('--state-hash must be a SHA-256 digest')
const stateHash = `0x${state.replace(/^0x/, '').toLowerCase()}`
if (/^0x0{64}$/.test(stateHash)) throw new Error('Empty state hash')
const provider = await localProvider(argument('rpc', 'http://127.0.0.1:8545'))
try {
  const manifest = await readManifest(argument('manifest', path.join(root, 'deployments', 'local.json')))
  await verifyManifest(provider, manifest)
  const registry = new Contract(manifest.address, manifest.abi, await provider.getSigner(0))
  const round = (await registry.currentRound()) + 1n
  const uri = argument('artifact-uri', `sha256:${stateHash.slice(2)}`)
  const receipt = await (await registry.submitCandidateCheckpoint(round, stateHash, uri)).wait()
  const checkpoint = await registry.checkpoints(round)
  if (checkpoint.stateHash.toLowerCase() !== stateHash || !checkpoint.exists) throw new Error('Checkpoint readback mismatch')
  const result = { network_type: 'local_development', chain_id: manifest.chain_id, contract: manifest.address,
    round: Number(round), state_hash: stateHash, transaction_hash: receipt.hash, block_number: receipt.blockNumber,
    status: 'CANDIDATE', independently_validated: false,
    note: 'Hash anchored and read back on the local EVM. No validator metrics or clinical validity were inferred.' }
  const output = path.resolve(argument('output', path.join(root, 'deployments', `local-anchor-${round}.json`)))
  await fs.mkdir(path.dirname(output), { recursive: true })
  await fs.writeFile(output, JSON.stringify(result, null, 2) + '\n', { flag: 'wx' })
  console.log(JSON.stringify(result, null, 2))
} finally { provider.destroy() }
