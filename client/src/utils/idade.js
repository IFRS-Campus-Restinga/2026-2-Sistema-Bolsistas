/** Menor de idade na data de hoje do servidor (datas AAAA-MM-DD, sem fuso). */
export function menorDeIdadeEm(nascimento, hoje) {
  if (!nascimento || !hoje) return false
  const [anoN, mesN, diaN] = nascimento.split('-').map(Number)
  const [anoH, mesH, diaH] = hoje.split('-').map(Number)
  const idade = anoH - anoN - (mesH < mesN || (mesH === mesN && diaH < diaN) ? 1 : 0)
  return idade < 18
}
