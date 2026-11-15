import { useEffect, useState } from 'react'
import { entrarComoPerfilDev, listarUsuariosDev } from '../api'
import { useAuth } from '../contexts/useAuth'
import { Spinner } from './Spinner'

const GRUPOS = [
  { role: 'ADMINISTRADOR', titulo: 'Administração' },
  { role: 'COORDENADOR_AREA', titulo: 'Coordenação de área' },
  { role: 'COORDENADOR_PROJETO', titulo: 'Coordenação de projeto' },
  { role: 'ALUNO', titulo: 'Alunos' },
]

const AREA = { ENSINO: 'Ensino', PESQUISA: 'Pesquisa', EXTENSAO: 'Extensão' }

/**
 * Seção "Trocar perfil" do menu do avatar, só no modo dev: entra como um dos usuários de
 * demonstração, agrupados por papel.
 */
export function TrocaPerfilDev() {
  const { me } = useAuth()
  const [usuarios, setUsuarios] = useState(null)
  const [trocandoPara, setTrocandoPara] = useState(null)
  const [erro, setErro] = useState('')
  const modoDev = Boolean(me?.modo_dev)

  useEffect(() => {
    if (!modoDev) return undefined
    let ativo = true
    listarUsuariosDev()
      .then((res) => (res.ok ? res.json() : Promise.reject(new Error())))
      .then((dados) => ativo && setUsuarios(dados))
      .catch(() => ativo && setErro('Não foi possível carregar os perfis de teste.'))
    return () => {
      ativo = false
    }
  }, [modoDev])

  if (!modoDev) return null

  async function trocar(slug) {
    setTrocandoPara(slug)
    setErro('')
    try {
      const res = await entrarComoPerfilDev(slug)
      if (!res.ok) throw new Error('Não foi possível trocar de perfil.')
      window.location.assign('/')
    } catch (e) {
      setErro(e.message)
      setTrocandoPara(null)
    }
  }

  return (
    <div className="border-t border-gray-100 bg-amber-50/40 py-1">
      <p className="px-3 pt-1.5 pb-1 text-[10px] font-bold tracking-[0.08em] text-amber-700 uppercase">
        Modo dev · trocar perfil
      </p>
      {!usuarios && !erro && (
        <div className="flex justify-center py-3">
          <Spinner size={14} />
        </div>
      )}
      <div className="max-h-72 overflow-y-auto">
        {usuarios &&
          GRUPOS.map((grupo) => {
            const doGrupo = usuarios.filter((usuario) => usuario.role === grupo.role)
            if (doGrupo.length === 0) return null
            return (
              <div key={grupo.role} className="py-0.5">
                <p className="px-3 pt-1 text-2xs font-medium text-gray-400">{grupo.titulo}</p>
                {doGrupo.map((usuario) => {
                  const atual = usuario.id === me.id
                  return (
                    <button
                      key={usuario.slug}
                      type="button"
                      role="menuitemradio"
                      aria-checked={atual}
                      disabled={atual || trocandoPara !== null}
                      onClick={() => trocar(usuario.slug)}
                      className={`flex w-full items-center gap-2 border-0 px-3 py-1.5 text-left text-sm leading-[normal] ${atual ? 'cursor-default bg-amber-100/70 font-medium text-amber-900' : 'cursor-pointer bg-transparent text-gray-700 enabled:hover:bg-gray-50'}`}
                    >
                      <span className="min-w-0 flex-1 truncate">{usuario.nome}</span>
                      {usuario.tipo_area && (
                        <span className="text-2xs text-gray-400">{AREA[usuario.tipo_area]}</span>
                      )}
                      {trocandoPara === usuario.slug && <Spinner size={12} />}
                    </button>
                  )
                })}
              </div>
            )
          })}
      </div>
      {erro && (
        <p className="px-3 py-1.5 text-2xs text-red-600" role="alert">
          {erro}
        </p>
      )}
    </div>
  )
}
