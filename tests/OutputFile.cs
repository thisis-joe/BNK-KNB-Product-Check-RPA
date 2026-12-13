using System.Text;

namespace Disclosure;

internal static class OutputFile
{
    internal static void WriteAtomic(string path, string content, Encoding encoding)
    {
        var temp = path + "." + Guid.NewGuid().ToString("N");
        try
        {
            File.WriteAllText(temp, content, encoding);
            File.Move(temp, path, overwrite: true);
        }
        finally
        {
            File.Delete(temp);
        }
    }
}
