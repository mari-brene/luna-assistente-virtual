// Localização do navegador, pedida só quando alguém pergunta do clima.
// Coordenadas arredondadas (~1 km) e guardadas por algumas horas; se a pessoa
// negar, a Luna não volta a pedir (ela pergunta a cidade no lugar).

export interface Coordenadas {
  lat: number;
  lon: number;
}

const CHAVE = "luna:local";
const CHAVE_NEGADO = "luna:local-negado";
const VALIDADE_MS = 6 * 60 * 60 * 1000;

// "clima", "tempo", "chover", "temperatura", "previsão", "frio", "calor", "graus"
const SOBRE_CLIMA = /\b(clima|tempo|chov\w*|chuva|temperatura|previs[aã]o|frio|calor|graus?)\b/i;

export const perguntaSobreClima = (frase: string): boolean => SOBRE_CLIMA.test(frase);

function ler<T>(chave: string): T | null {
  try {
    const bruto = localStorage.getItem(chave);
    return bruto ? (JSON.parse(bruto) as T) : null;
  } catch {
    return null;
  }
}

function gravar(chave: string, valor: unknown): void {
  try {
    localStorage.setItem(chave, JSON.stringify(valor));
  } catch {
    /* ignora */
  }
}

/** Coordenadas já conhecidas (sem pedir nada ao usuário). */
export function localizacaoGuardada(): Coordenadas | null {
  const salvo = ler<Coordenadas & { em: number }>(CHAVE);
  if (!salvo || Date.now() - salvo.em > VALIDADE_MS) return null;
  return { lat: salvo.lat, lon: salvo.lon };
}

/** Pede a localização ao navegador (no máximo uma vez, se a pessoa negar). */
export function pedirLocalizacao(): Promise<Coordenadas | null> {
  const guardada = localizacaoGuardada();
  if (guardada) return Promise.resolve(guardada);
  if (!("geolocation" in navigator) || ler<boolean>(CHAVE_NEGADO)) return Promise.resolve(null);
  return new Promise((resolver) => {
    navigator.geolocation.getCurrentPosition(
      (posicao) => {
        const coords = {
          lat: Math.round(posicao.coords.latitude * 100) / 100,
          lon: Math.round(posicao.coords.longitude * 100) / 100,
        };
        gravar(CHAVE, { ...coords, em: Date.now() });
        resolver(coords);
      },
      (erro) => {
        if (erro.code === erro.PERMISSION_DENIED) gravar(CHAVE_NEGADO, true);
        resolver(null);
      },
      { enableHighAccuracy: false, timeout: 8000, maximumAge: 30 * 60 * 1000 },
    );
  });
}
