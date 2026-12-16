# anki-card

**Selecione um texto em qualquer programa, aperte `Super+A` e ganhe um card no Anki: tradução, expressão-chave destacada, explicação e áudio com voz natural.**

[🇺🇸 Read in English](README.md)

Repetição espaçada funciona, mas copiar frase por frase para o Anki mata o hábito. O anki-card transforma isso em uma tecla enquanto você lê: no navegador (ElevenReader, Kindle Cloud Reader, Google Play Livros, qualquer site), num leitor de PDF, num app de e-book, em qualquer lugar onde dê para selecionar texto.

Funciona com **qualquer par de idiomas**: espanhol → português, inglês → português, japonês → inglês…

## O que acontece quando você aperta a tecla

1. O anki-card pega o texto selecionado (sem `Ctrl+C`) e o título da janela, normalmente o nome do livro.
2. O Claude traduz **no contexto**, escolhe a expressão mais difícil ou útil e explica: expressões idiomáticas, gramática, falsos cognatos.
3. Abre uma janelinha de revisão. Edite o que quiser, ouça o áudio e aperte **Enter**.
4. O card vai para o Anki com o áudio.

**Frente do card:** a frase, com a expressão-chave destacada, e o áudio.
**Verso:** tradução, expressão-chave, notas e fonte.

## Requisitos

- **Linux** com X11 (XFCE, GNOME, KDE, Cinnamon, MATE…). No Wayland também funciona, mas sem o título do livro.
- **Anki** com o add-on **[AnkiConnect](https://ankiweb.net/shared/info/2055492159)**. No Anki: *Ferramentas → Complementos → Obter complementos…*, digite o código `2055492159` e reinicie o Anki.
- **Um tradutor**. Veja [Escolhendo o tradutor](#escolhendo-o-tradutor).
- Python 3 com GTK 3, `xclip` e `xprop`. O instalador avisa o que estiver faltando.

O áudio é gerado com o [edge-tts](https://github.com/rany2/edge-tts) (vozes neurais da Microsoft, grátis, sem chave). O texto a ser falado é enviado ao serviço de voz da Microsoft.

## Instalação

```bash
git clone https://github.com/Midnight-Purple/anki-card.git
cd anki-card
./install.sh
```

O instalador:
- instala só para o seu usuário (sem `sudo`) em `~/.local/share/anki-card`;
- cria um ambiente Python próprio com `edge-tts`, `anthropic` e `google-genai`;
- pergunta qual idioma você está aprendendo, para qual idioma traduzir e qual baralho usar;
- se você não tiver o Claude Code, oferece usar uma chave gratuita do Gemini;
- configura o **Super+A** no XFCE e no GNOME. Em outros ambientes, crie um atalho que rode `~/.local/bin/anki-card`.

Para remover: `./uninstall.sh`. Seus cards e sua configuração continuam lá.

## Escolhendo o tradutor

| `backend` | Do que precisa | Custo | Observações |
|---|---|---|---|
| `claude-cli` | [Claude Code](https://claude.com/claude-code) instalado e logado | Incluído na assinatura do Claude | Padrão quando o `claude` está instalado. ~3 s por card. |
| `gemini-api` | Uma [chave gratuita da API do Gemini](https://aistudio.google.com/apikey) | Tem plano gratuito | Melhor opção para quem não tem Claude Code. No plano gratuito, o Google pode usar seus textos para melhorar os produtos dele. |
| `claude-api` | Uma [chave da API da Anthropic](https://platform.claude.com/) | Pago por uso, fração de centavo por card | |
| `antigravity` | O [Antigravity CLI](https://antigravity.google/docs/cli) do Google (`agy`) instalado e logado | Seu plano do Antigravity | **Experimental, só se você escolher.** Leia o aviso abaixo. ~9 s por card. |

Com `"backend": "auto"` (o padrão), o anki-card usa o Claude Code se estiver instalado; se não, a chave de API que estiver configurada. Ele nunca escolhe o Antigravity sozinho.

Coloque as chaves no arquivo de configuração (`"gemini_api_key"` ou `"anthropic_api_key"`), e não só no `~/.bashrc`: programas abertos por atalho de teclado não enxergam variáveis exportadas lá. O instalador deixa o arquivo legível só por você.

> **⚠ Sobre a opção Antigravity.** Ela roda o `agy` oficial no modo de linha de comando, com o seu login. Os termos do Google proíbem acessar o serviço por software de terceiros, e até dezembro de 2026 o Google não deixou claro se um script que abre o CLI oficial conta como isso. Usuários no fórum do Google relatam que violações podem levar à suspensão das contas do Antigravity e do Gemini CLI. Use por sua conta e risco; a API do Gemini com chave é o jeito seguro de usar o Gemini. Cada card também aparece como uma conversa no seu histórico do Antigravity.

## Atalhos na janela

| Tecla | Ação |
|---|---|
| `Enter` | Salvar no Anki |
| `Shift+Enter` | Quebrar linha |
| `Ctrl+R` | Traduzir de novo (depois de editar o texto) |
| `Ctrl+O` | Ouvir o áudio |
| `Esc` | Cancelar |

Se o Anki estiver fechado, o anki-card abre ele. Cards duplicados são recusados.

## Configuração

Fica em `~/.config/anki-card/config.json`. Todas as chaves são opcionais; veja o [`config.example.json`](config.example.json). Exemplo para quem lê em espanhol e estuda em português:

```json
{
  "source_language": "Spanish",
  "target_language": "Brazilian Portuguese",
  "deck": "Espanhol::Leitura",
  "ui_language": "pt"
}
```

- `voice`: escolha outra voz, por exemplo `"es-MX-DaliaNeural"`. Para ver todas: `~/.local/share/anki-card/venv/bin/edge-tts --list-voices`.
- `backend`: qual tradutor usar (veja acima).
- `claude_cli_model`, `claude_api_model`, `gemini_model`, `antigravity_model`: o padrão são modelos pequenos e rápidos, que respondem em poucos segundos e custam quase nada por card. Para notas mais ricas, escolha um maior, como `"sonnet"` no Claude Code.
- `note_type` e `field_names`: para usar um tipo de nota que você já tem no Anki, com campos em português.

## Dicas

- **Áudio em cards antigos ou feitos de outro jeito?** O add-on [HyperTTS](https://ankiweb.net/shared/info/111623432) gera em lote dentro do Anki.
- **Selecione a frase inteira**, não só a palavra. O Claude usa o contexto, e a gente lembra melhor de palavras em contexto. Três cliques costumam selecionar o parágrafo.
- Os cards seguem o modo noturno do Anki.

## Licença

[MIT](LICENSE)
