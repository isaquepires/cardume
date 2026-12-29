"""Links and simple formatting in what people write."""

import time

from django.test import SimpleTestCase

from trabalho.textos import formatar, sem_marcas


def link(endereco, texto=None):
    return f'<a href="{endereco}" rel="nofollow noopener noreferrer" target="_blank">{texto or endereco}</a>'


class FormatarTestes(SimpleTestCase):
    def conferir(self, casos):
        for texto, esperado in casos.items():
            with self.subTest(texto=texto):
                self.assertHTMLEqual(formatar(texto), esperado)

    def test_marcas(self):
        self.conferir(
            {
                "*sim* e **sim**, _talvez_ ou ~não~.": "<p><strong>sim</strong> e <strong>sim</strong>, <em>talvez</em> ou <s>não</s>.</p>",
                "_*os dois*_": "<p><em><strong>os dois</strong></em></p>",
                '"*citado*" (*entre*)': "<p>&quot;<strong>citado</strong>&quot; (<strong>entre</strong>)</p>",
                "2*3*4, nome_do_campo, * solto * e ** nada **": "<p>2*3*4, nome_do_campo, * solto * e ** nada **</p>",
                "*uma\nlinha*": "<p>*uma<br>linha*</p>",
                # crossed marks: the second one stays as typed
                "*a _b* c_": "<p><strong>a _b</strong> c_</p>",
            }
        )

    def test_paragrafos_e_listas(self):
        self.conferir(
            {
                "": "",
                None: "",
                "Um\r\nDois\n\n\nTrês": "<p>Um<br>Dois</p><p>Três</p>",
                "Levar:\n- *tinta*\n- pincel\nFim": "<p>Levar:</p><ul><li><strong>tinta</strong></li><li>pincel</li></ul><p>Fim</p>",
                "1. Medir\n2) Cortar\n- Limpar": "<ol><li>Medir</li><li>Cortar</li></ol><ul><li>Limpar</li></ul>",
                "3. Pintar": '<ol start="3"><li>Pintar</li></ol>',
                "-5 graus\n1.500 peças": "<p>-5 graus<br>1.500 peças</p>",
            }
        )

    def test_links(self):
        self.conferir(
            {
                "Veja https://a.example/x_y_z?b=1&c=2.": f"<p>Veja {link('https://a.example/x_y_z?b=1&amp;c=2')}.</p>",
                "(www.a.example)": f"<p>({link('https://www.a.example', 'www.a.example')})</p>",
                "https://a.example/Peixe_(animal)": f"<p>{link('https://a.example/Peixe_(animal)')}</p>",
                "*https://a.example*": f"<p><strong>{link('https://a.example')}</strong></p>",
                "Fale com ana@a.example!": f"<p>Fale com {link('mailto:ana@a.example', 'ana@a.example')}!</p>",
                "- https://a.example": f"<ul><li>{link('https://a.example')}</li></ul>",
                "https:// e www. e javascript:alert(1)": "<p>https:// e www. e javascript:alert(1)</p>",
            }
        )

    def test_nada_do_texto_vira_html(self):
        for texto in (
            '<script>alert("x")</script>',
            'https://a.example/"onmouseover="alert(1)',
            "https://a.example/'><img src=x onerror=alert(1)>",
            "*<b onclick=x>*",
            "\ue0000\ue001 \ue0005\ue001 https://a.example",
        ):
            with self.subTest(texto=texto):
                saida = str(formatar(texto))
                limpa = saida.replace(link("https://a.example"), "")
                for perigo in ("<script", "<img", "<b ", '"onmouseover', "\ue000", "\ue001"):
                    self.assertNotIn(perigo, limpa)

    def test_texto_enorme_nao_trava(self):
        for pedaco in ("*a ", "_a ", "**a", "~", "(((", "www.", "a@", "- ", "a.b", "https://x)"):
            with self.subTest(pedaco=pedaco):
                inicio = time.process_time()
                formatar(pedaco * 20000)
                self.assertLess(time.process_time() - inicio, 2)

    def test_sem_marcas(self):
        self.assertEqual(
            sem_marcas("*Veja* _isto_ em https://a.example/_b_/c e nome_do_campo\n- ~nada~"),
            "Veja isto em https://a.example/_b_/c e nome_do_campo\n- nada",
        )

    def test_mencoes(self):
        bia = '<strong class="mencao">@Bia Lima</strong>'
        self.assertHTMLEqual(
            formatar("*@Bia Lima*, veja com @Bia e @Biaa (x@Bia)", ["@Bia", "@Bia Lima"]),
            f'<p><strong>{bia}</strong>, veja com <strong class="mencao">@Bia</strong> e @Biaa (x@Bia)</p>',
        )
        self.assertHTMLEqual(formatar("_@<b>_", ["@<b>"]), '<p><em><strong class="mencao">@&lt;b&gt;</strong></em></p>')
