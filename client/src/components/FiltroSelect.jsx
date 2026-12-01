import { Select } from './FormField'

/**
 * Filtro compacto (ano, edital) com a opção "todos".
 *
 * Props: label, value, onChange(valor), opcoes [{ valor, rotulo }], rotuloTodos
 */
export function FiltroSelect({ label, value, onChange, opcoes, rotuloTodos }) {
  return (
    <label className="flex items-center gap-2 text-[13px] text-gray-500">
      {label}
      <Select
        className="h-8! w-auto! min-w-36 py-0! text-[13px]"
        value={value}
        onChange={(e) => onChange(e.target.value)}
      >
        {opcoes.map((opcao) => (
          <option key={opcao.valor} value={opcao.valor}>
            {opcao.rotulo}
          </option>
        ))}
        <option value="todos">{rotuloTodos}</option>
      </Select>
    </label>
  )
}
