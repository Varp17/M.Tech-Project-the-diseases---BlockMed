import { dependency } from './dependencies.mjs'
import path from 'node:path'
import { argument, root } from './lib.mjs'

const port = Number(argument('port', '8545'))
const ganache = dependency('ganache')
if (!Number.isInteger(port) || port < 1 || port > 65535) throw new Error('Invalid port')
const server = ganache.server({ chain: { chainId: 31337, networkId: 31337, hardfork: 'shanghai' },
  wallet: { deterministic: true, totalAccounts: 10, defaultBalance: 1000 },
  database: { dbPath: path.resolve(argument('db', path.join(root, 'chain-data'))) },
  logging: { quiet: true } })
await server.listen(port, '127.0.0.1')
console.log(`BlockMed development EVM: http://127.0.0.1:${port} (chain 31337). Predictable development accounts; no real funds or hospital identities. Do not expose this port.`)
let stopping = false
async function stop() { if (stopping) return; stopping = true; await server.close() }
process.on('SIGINT', stop)
process.on('SIGTERM', stop)
