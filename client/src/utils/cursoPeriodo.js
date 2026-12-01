/** Curso com o período, como no protótipo ("TADS · 4º período"); só o curso se não houver. */
export function cursoComPeriodo(curso, periodo) {
  return [curso, periodo && `${periodo}º período`].filter(Boolean).join(' · ')
}
