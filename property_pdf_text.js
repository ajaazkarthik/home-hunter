// Read local PDF text page by page using the macOS PDFKit framework.
ObjC.import('PDFKit');
function run(argv) {
    const doc = $.PDFDocument.alloc.initWithURL($.NSURL.fileURLWithPath(argv[0]));
    if (!doc || doc.isNil() || doc.isLocked) throw Error('Unreadable or locked PDF');
    const pages = [];
    for (let i = 0; i < doc.pageCount; i++) {
        const value = doc.pageAtIndex(i).string;
        pages.push(ObjC.unwrap(value) || '');
    }
    return JSON.stringify(pages);
}
