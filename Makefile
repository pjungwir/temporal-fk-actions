# Diagrams of temporal foreign key referential actions.
#
#   make            the markdown, its diagrams, and the HTML
#   make md         just the markdown and diagrams
#   make html       just the HTML (re-run after editing theme.css)
#   make verify     replay every scenario against a real server
#   make force      re-render every PNG, not only the changed ones
#   make clean      remove everything generated
#
# generate.py only calls ditaa for diagrams whose art changed, so editing prose
# in scenarios.yaml and running `make` costs a fraction of a second.
#
# ditaa comes from `apt install ditaa`; point $DITAA at it if it is elsewhere:
#   make DITAA='java -jar /path/to/ditaa.jar'
#
# verify needs a server built from the valid-time branch:
#   make verify PSQL='psql -h /tmp/sock -U you -d postgres'

MD    := temporal-fk-actions.md
HTML  := temporal-fk-actions.html
THEME := theme.css

export DITAA
export PSQL

.PHONY: all md html verify force clean

all: md html

md: $(MD)

html: $(HTML)

$(MD): scenarios.yaml generate.py
	./generate.py

$(HTML): $(MD) $(THEME) md_to_html.py
	./md_to_html.py

verify:
	./verify.py

force:
	./generate.py --force-images
	$(MAKE) html

$(THEME):
	./md_to_html.py --write-theme

clean:
	rm -rf diagrams $(MD) $(HTML) __pycache__
