import { setupServer } from 'msw/node'

// Tests add the answers they need with server.use(...). Anything not answered fails loudly.
export const server = setupServer()
