import csv
import io

from sqlmodel import Session, select

from backend.db.database import chronological
from backend.db.models import TableCell, TableColumn


def grid(db: Session) -> dict:
    columns = db.exec(select(TableColumn).order_by(TableColumn.id)).all()
    values = {paper.id: {} for paper in chronological(db)}
    for cell in db.exec(select(TableCell)):
        values[cell.paper_id][cell.column_id] = cell.value
    return {'columns': columns, 'values': values}


def export_rows(db: Session, fmt: str) -> str:
    table = grid(db)
    columns = table['columns']
    rows = [['Paper', 'Author', 'Year', *(column.name for column in columns)]]
    for paper in chronological(db):
        values = table['values'][paper.id]
        rows.append([paper.title, paper.author, str(paper.year or ''),
                     *(values.get(col.id, '') for col in columns)])
    if fmt == 'csv':
        out = io.StringIO(newline='')
        writer = csv.writer(out)
        for row in rows:
            writer.writerow(["'" + v if v.lstrip().startswith(('=', '+', '-', '@')) else v for v in row])
        return out.getvalue()
    if fmt == 'md':
        rows.insert(1, ['---'] * len(rows[0]))
        def md(value: str) -> str:
            return value.replace('\\', '\\\\').replace('|', r'\|').replace('\n', '<br>')
        return ''.join('| ' + ' | '.join(map(md, row)) + ' |\n' for row in rows)

    escape = {char: '\\' + char for char in '&%$#_{}'}
    escape.update({'\\': r'\textbackslash{}', '~': r'\textasciitilde{}', '^': r'\textasciicircum{}', '\n': ' '})
    lines = [r'\begin{tabular}{' + 'l' * len(rows[0]) + '}']
    for row in rows:
        lines.append(' & '.join(v.translate(str.maketrans(escape)) for v in row) + r' \\')
    lines.insert(2, r'\hline')
    return '\n'.join([*lines, r'\end{tabular}'])
