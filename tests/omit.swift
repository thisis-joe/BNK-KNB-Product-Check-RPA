import PDFKit
// Only run inside the temporary test directory. Never overwrite the source.
let pdf = PDFDocument(url: URL(fileURLWithPath: "original.pdf"))!
pdf.removePage(at: 2)
precondition(pdf.write(to: URL(fileURLWithPath: "data/product.pdf")))
