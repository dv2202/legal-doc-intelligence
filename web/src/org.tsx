import { createContext, useContext, useState, type ReactNode } from 'react'

// The org the API acts for. In production the API gateway sets it from the user's SSO session;
// in this prototype the header switch chooses it, so isolation can be demonstrated.
export const ORGS = ['org_a', 'org_b'] as const

let currentOrg = localStorage.getItem('conqr.org') || 'org_a'
export const getOrg = () => currentOrg

const Ctx = createContext<{ org: string; setOrg: (o: string) => void }>({ org: currentOrg, setOrg: () => {} })

export function OrgProvider({ children }: { children: ReactNode }) {
  const [org, set] = useState(currentOrg)
  const setOrg = (o: string) => {
    currentOrg = o
    localStorage.setItem('conqr.org', o)
    set(o)
  }
  return <Ctx.Provider value={{ org, setOrg }}>{children}</Ctx.Provider>
}

// eslint-disable-next-line react-refresh/only-export-components
export const useOrg = () => useContext(Ctx)
