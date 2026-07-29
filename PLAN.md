Write a script that generates diagrams of how temporal foreign key CASCADE/SET NULL/SET DEFAULT works in Postgres (according to ~/src/postgres/repo on the branch valid-time).

Write a yaml file here with all the scenarios to draw.
It should allow grouping scenarios into sections and subsections and subsubsections.

The sections are ON UPDATE NO ACTION, ON UPDATE CASCADE, ON UPDATE SET NULL, ON UPDATE SET DEFAULT, ON DELETE NO ACTION, ON DELETE CASCADE, ON DELETE SET NULL, ON DELETE SET DEFAULT.

The subsections are for commands using FOR PORTION OF, commands not using FOR PORTION OF and changing only the id, commands not using FOR PORTION OF and changing only valid_at, and commands not using FOR PORTION OF and changing both.

The subsubsections are for different arrangements of valid-time between the pk & fk rows.

Write a script in python that reads the YAML file and draws ascii-art diagrams showing the pre-conditions in both tables, and the result in both tables. Then it should use ditaa to convert those to png files.

Finally the script should output a big .md file with all the scenarios, embedding the diagrams along with the command that was run.

The script doesn't need to actually run the SQL commands in a real Postgres database. It should just have functions that compute what the resulting rows are for a given kind of trigger and the command that was run.
